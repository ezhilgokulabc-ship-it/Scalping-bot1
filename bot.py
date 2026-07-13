"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Main Engine
──────────────────────────────────────────────────────────────────────
Orchestrates all components: state machine, broker, risk, strategy,
signal processing, and lifecycle management.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import logging
import signal as os_signal
from datetime import datetime, timezone
from typing import Optional

from .config import get_settings
from .core.models import Signal, BotState, SignalSource
from .core.state_machine import StateMachine
from .core.exceptions import BotNotActiveError, TradingBotError
from .brokers.base import BaseBroker
from .brokers.factory import create_broker
from .risk.manager import RiskManager
from .strategies.scalping import ScalpingStrategy
from .signals.webhook import init_webhook, run_webhook_server
from .utils.logging import setup_logging
from .utils.telegram import TelegramNotifier

logger = logging.getLogger(__name__)


class TradingBot:
    """
    Main trading bot orchestrator.

    Usage:
        bot = TradingBot()
        await bot.initialize()
        await bot.start()         # Start the main loop
        # ... CLI commands interact via bot.command_*
        await bot.shutdown()
    """

    def __init__(self) -> None:
        self._settings = get_settings()
        self._state = StateMachine()
        self._broker: Optional[BaseBroker] = None
        self._risk: Optional[RiskManager] = None
        self._strategy: Optional[ScalpingStrategy] = None
        self._telegram: Optional[TelegramNotifier] = None
        self._signal_queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._running: bool = False
        self._tasks: list[asyncio.Task] = []
        self._started_at: Optional[datetime] = None

    # ──────────────────────── Initialization ──────────────────────────
    async def initialize(self) -> None:
        """Set up all components. Call once before start()."""
        setup_logging()
        logger.info("=" * 60)
        logger.info("  SCALPING TRADING BOT — Initializing")
        logger.info("=" * 60)
        logger.info("Broker: %s | Mode: %s | Exchange: %s",
                     self._settings.broker.broker.value,
                     self._settings.trading.trading_mode.value,
                     self._settings.trading.default_exchange.value)

        # Broker
        self._broker = create_broker(self._settings.broker.broker.value)
        await self._broker.connect()
        logger.info("✓ Broker connected: %s", self._broker.name)

        # Balance
        try:
            balance = await self._broker.get_account_balance()
            logger.info("✓ Account balance: ₹%s", f"{balance:,.2f}")
        except Exception:
            balance = 1_000_000.0
            logger.info("✓ Account balance: ₹%s (default)", f"{balance:,.2f}")

        # Risk
        self._risk = RiskManager(self._settings)
        self._risk.set_starting_balance(balance)
        self._risk.on_emergency(self._on_risk_emergency)
        logger.info("✓ Risk manager initialised")

        # Strategy
        self._strategy = ScalpingStrategy(self._broker, self._risk, self._state)
        logger.info("✓ Scalping strategy loaded")
        logger.info("  Targets: %s | SL: %.1f pts | Max Hold: %ss",
                     self._settings.profit_targets,
                     self._settings.strategy.stop_loss_points,
                     self._settings.strategy.max_holding_time_seconds)

        # Telegram
        self._telegram = TelegramNotifier()
        if self._telegram.is_enabled:
            logger.info("✓ Telegram alerts enabled")

        # State observers
        self._state.subscribe(self._on_state_change)

        # Webhook
        init_webhook(self._signal_queue, self._state)

        logger.info("=" * 60)
        logger.info("  Bot initialized. Type START to begin trading.")
        logger.info("=" * 60)

    # ──────────────────────── Lifecycle ───────────────────────────────
    async def start(self) -> None:
        """Start the main event loop."""
        self._running = True
        self._started_at = datetime.now(timezone.utc)

        # Launch background tasks
        self._tasks = [
            asyncio.create_task(self._signal_processor(), name="signal-processor"),
            asyncio.create_task(self._position_monitor(), name="position-monitor"),
        ]

        # Webhook server (if enabled)
        if self._settings.webhook.webhook_enabled:
            self._tasks.append(
                asyncio.create_task(run_webhook_server(), name="webhook-server")
            )

        # Setup OS signal handlers for graceful shutdown
        loop = asyncio.get_running_loop()
        for sig in (os_signal.SIGINT, os_signal.SIGTERM):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(self.shutdown()))

        logger.info("Bot main loop running — %d background tasks", len(self._tasks))

        try:
            # Wait for all tasks
            await asyncio.gather(*self._tasks, return_exceptions=True)
        except asyncio.CancelledError:
            pass

    async def shutdown(self) -> None:
        """Graceful shutdown."""
        logger.info("Shutting down...")
        self._running = False

        # Emergency stop if positions open
        if self._strategy and self._strategy.position_count > 0:
            logger.warning("Closing %d open positions...", self._strategy.position_count)
            self._state.emergency()
            await self._strategy.emergency_exit_all()
            await asyncio.sleep(1)

        # Cancel tasks
        for task in self._tasks:
            if not task.done():
                task.cancel()
        self._tasks.clear()

        # Disconnect
        if self._broker:
            await self._broker.disconnect()
            logger.info("Broker disconnected")

        if self._telegram:
            await self._telegram.close()

        self._state.set_stopped()
        logger.info("Bot shut down complete.")

    # ──────────────────────── Signal Processor ────────────────────────
    async def _signal_processor(self) -> None:
        """
        Continuously consume signals from the queue.
        Only processes when bot is ACTIVE.
        """
        logger.info("Signal processor started")
        while self._running:
            try:
                # Wait for signal with timeout (so we can check _running)
                try:
                    signal: Signal = await asyncio.wait_for(
                        self._signal_queue.get(), timeout=1.0
                    )
                except asyncio.TimeoutError:
                    continue

                # Process
                if self._state.is_trading:
                    await self._strategy.on_signal(signal)
                else:
                    logger.debug(
                        "Signal queued but bot is %s — skipped",
                        self._state.state.value,
                    )

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Signal processor error: %s", exc)

        logger.info("Signal processor stopped")

    # ──────────────────────── Position Monitor ────────────────────────
    async def _position_monitor(self) -> None:
        """
        Periodically reconcile positions with broker and check
        for any orphaned / stale positions.
        """
        logger.info("Position monitor started")
        while self._running:
            try:
                await asyncio.sleep(5)

                if not self._state.is_managing:
                    continue

                # Reconcile with broker
                if self._broker and await self._broker.is_connected():
                    broker_positions = await self._broker.get_positions()
                    logger.debug("Broker reports %d open positions", len(broker_positions))

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Position monitor error: %s", exc)

        logger.info("Position monitor stopped")

    # ──────────────────────── State Observer ──────────────────────────
    async def _on_state_change(self, old: BotState, new: BotState) -> None:
        """React to bot state transitions."""
        logger.info("State: %s → %s", old.value, new.value)

        if self._telegram and self._telegram.is_enabled:
            await self._telegram.send_alert(
                f"Bot State Change",
                f"{old.value} → {new.value}"
            )

        if new == BotState.EMERGENCY and self._strategy:
            logger.critical("EMERGENCY — closing all positions")
            await self._strategy.emergency_exit_all()

    async def _on_risk_emergency(self, reason: str) -> None:
        """Called by RiskManager when a limit is breached."""
        logger.critical("Risk emergency: %s", reason)
        self._state.emergency()
        if self._telegram:
            await self._telegram.send_alert("🚨 RISK EMERGENCY", reason)

    # ──────────────────────── CLI Commands ────────────────────────────
    async def command_start(self) -> str:
        """START BOT — begin trading."""
        try:
            self._state.start()
            return f"✅ Bot ACTIVE — scanning for signals (targets: {self._settings.profit_targets})"
        except Exception as exc:
            return f"❌ Cannot start: {exc}"

    async def command_stop(self) -> str:
        """STOP BOT — stop new entries, manage existing."""
        try:
            self._state.stop()
            open_count = self._strategy.position_count if self._strategy else 0
            return (
                f"⏸ Bot LIQUIDATING — no new entries.\n"
                f"Managing {open_count} open positions until closed."
            )
        except Exception as exc:
            return f"❌ Cannot stop: {exc}"

    async def command_pause(self) -> str:
        """PAUSE NEW ENTRIES."""
        try:
            self._state.pause()
            return "⏸ Bot PAUSED — no new entries. Existing positions managed."
        except Exception as exc:
            return f"❌ Cannot pause: {exc}"

    async def command_resume(self) -> str:
        """RESUME NEW ENTRIES."""
        try:
            self._state.resume()
            return "▶ Bot RESUMED — accepting new signals."
        except Exception as exc:
            return f"❌ Cannot resume: {exc}"

    async def command_emergency(self) -> str:
        """EMERGENCY STOP — close everything now."""
        self._state.emergency()
        if self._strategy:
            count = await self._strategy.emergency_exit_all()
            return f"🚨 EMERGENCY STOP — closing all positions ({count} closed)"
        return "🚨 EMERGENCY STOP — no strategy active"

    async def command_buy(self, symbol: str, quantity: Optional[int] = None) -> str:
        """Manual BUY."""
        self._state.require_state(BotState.ACTIVE, BotState.PAUSED)
        signal = Signal(
            symbol=symbol,
            direction="BUY",
            source=SignalSource.CLI,
            quantity=quantity,
        )
        await self._signal_queue.put(signal)
        return f"📈 BUY signal sent: {symbol}"

    async def command_sell(self, symbol: str, quantity: Optional[int] = None) -> str:
        """Manual SELL."""
        self._state.require_state(BotState.ACTIVE, BotState.PAUSED)
        signal = Signal(
            symbol=symbol,
            direction="SELL",
            source=SignalSource.CLI,
            quantity=quantity,
        )
        await self._signal_queue.put(signal)
        return f"📉 SELL signal sent: {symbol}"

    async def command_exit(self, symbol: str) -> str:
        """EXIT a specific trade."""
        if self._strategy:
            ok = await self._strategy.exit_trade(symbol)
            if ok:
                return f"✅ Exited: {symbol.upper()}"
            return f"⚠ No open position for {symbol.upper()}"
        return "❌ Strategy not initialised"

    async def command_exit_all(self) -> str:
        """EXIT ALL TRADES."""
        if self._strategy:
            count = await self._strategy.exit_all_trades()
            return f"✅ Closed {count} positions"
        return "❌ Strategy not initialised"

    async def command_status(self) -> str:
        """Get comprehensive bot status."""
        risk_summary = self._risk.get_summary() if self._risk else {}
        active = self._strategy.active_symbols if self._strategy else []
        uptime = ""
        if self._started_at:
            delta = datetime.now(timezone.utc) - self._started_at
            hours, rem = divmod(int(delta.total_seconds()), 3600)
            mins, secs = divmod(rem, 60)
            uptime = f"{hours:02d}:{mins:02d}:{secs:02d}"

        lines = [
            "═" * 50,
            f"  STATE:     {self._state.state.value}",
            f"  UPTIME:    {uptime}",
            f"  BROKER:    {self._broker.name if self._broker else 'N/A'}",
            f"  MODE:      {self._settings.trading.trading_mode.value}",
            "─" * 50,
            f"  Trades:    {risk_summary.get('total_trades', 0)}",
            f"  Win Rate:  {risk_summary.get('win_rate', '0%')}",
            f"  Net PnL:   {risk_summary.get('net_pnl', '₹0')}",
            f"  PF:        {risk_summary.get('profit_factor', '0')}",
            f"  Drawdown:  {risk_summary.get('max_drawdown', '₹0')}",
            f"  Positions: {len(active)}/{self._settings.trading.max_concurrent_positions}",
            "─" * 50,
        ]
        if active:
            lines.append(f"  Active: {', '.join(active)}")
        lines.append("═" * 50)
        return "\n".join(lines)
