"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Strategy Engine
──────────────────────────────────────────────────────────────────────
The core scalping strategy: ultra-short trades with tight targets
and stop losses.  Manages the full lifecycle of a position from
entry signal → execution → exit management.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from ..config import get_settings
from ..core.models import (
    Signal, Order, Position, Trade, BotState, OrderStatus,
    PositionStatus,
)
from ..core.state_machine import StateMachine
from ..core.exceptions import BotNotActiveError
from ..brokers.base import BaseBroker
from ..risk.manager import RiskManager

logger = logging.getLogger(__name__)


class ScalpingStrategy:
    """
    Ultra-short scalping strategy (30s–5min holding).

    Rules:
    - Enter on valid signal (BUY/SELL)
    - Place stop loss at entry ± SL points
    - Place profit targets at entry ± target points
    - Trail stop (if enabled) after first target hit
    - Max holding time enforced
    - Auto-exit on target, SL, or timeout
    """

    def __init__(
        self,
        broker: BaseBroker,
        risk_manager: RiskManager,
        state_machine: StateMachine,
    ) -> None:
        self._broker = broker
        self._risk = risk_manager
        self._state = state_machine
        self._settings = get_settings()
        self._active_positions: dict[str, Position] = {}

    # ──────────────────────── Signal Processing ───────────────────────
    async def on_signal(self, signal: Signal) -> Optional[Position]:
        """
        Process an incoming trading signal.

        Returns:
            Position if a new position was opened, None otherwise.
        """
        # Guard: bot must be ACTIVE
        if not self._state.is_trading:
            logger.info("Signal ignored — bot state is %s", self._state.state.value)
            return None

        logger.info("Processing signal: %s %s %s", signal.symbol, signal.direction, signal.source)

        # Get current price
        try:
            ltp = await self._broker.get_ltp(
                signal.symbol, signal.exchange or "NFO"
            )
        except Exception as exc:
            logger.error("Failed to get LTP for %s: %s", signal.symbol, exc)
            return None

        # Check if already have position on this symbol
        if signal.symbol in self._active_positions:
            logger.info("Already holding %s — signal skipped", signal.symbol)
            return None

        # Risk check
        try:
            await self._risk.check_signal(signal, ltp)
        except Exception as exc:
            logger.warning("Risk check failed: %s", exc)
            return None

        # Resolve instrument
        try:
            instrument = await self._broker.get_instrument(
                signal.symbol, signal.exchange or "NFO"
            )
        except Exception as exc:
            logger.error("Instrument lookup failed: %s", exc)
            return None

        # Calculate quantity
        try:
            balance = await self._broker.get_account_balance()
        except Exception:
            balance = 100_000.0

        quantity = self._risk.calculate_quantity(ltp, instrument.lot_size, balance)
        if signal.quantity:
            quantity = signal.quantity

        # Execute entry
        position = await self._execute_entry(signal, quantity, ltp)

        if position is None:
            logger.error("Entry execution failed for %s", signal.symbol)
            return None

        # Track & manage
        self._active_positions[signal.symbol] = position
        self._risk.increment_positions()

        # Launch async position management
        asyncio.create_task(self._manage_position(position))

        return position

    async def _execute_entry(
        self, signal: Signal, quantity: int, ltp: float,
    ) -> Optional[Position]:
        """Place the entry order and build a Position."""
        order = Order(
            signal_id=signal.id,
            symbol=signal.symbol,
            exchange=signal.exchange or "NFO",
            direction=signal.direction,
            product=signal.product or "MIS",
            order_type="MARKET",
            quantity=quantity,
        )

        try:
            filled = await self._broker.place_order(order)
        except Exception as exc:
            logger.error("Entry order failed: %s", exc)
            return None

        if not filled.is_filled:
            logger.error("Entry order not filled — status: %s", filled.status)
            return None

        avg_price = filled.average_price
        direction = signal.direction

        # Calculate SL and targets
        if direction == "BUY":
            stop_loss = avg_price - self._settings.strategy.stop_loss_points
            targets = [avg_price + t for t in self._settings.profit_targets]
        else:
            stop_loss = avg_price + self._settings.strategy.stop_loss_points
            targets = [avg_price - t for t in self._settings.profit_targets]

        position = Position(
            symbol=signal.symbol,
            exchange=signal.exchange or "NFO",
            direction=direction,
            product=signal.product or "MIS",
            quantity=quantity,
            entry_price=avg_price,
            current_price=avg_price,
            stop_loss=stop_loss,
            targets=targets,
            trailing_sl=self._settings.strategy.trailing_stop_loss,
            entry_order_id=filled.broker_order_id or "",
        )

        logger.info(
            "ENTRY %s %s @ %.2f | Qty: %d | SL: %.2f | Targets: %s",
            position.symbol, position.direction,
            position.entry_price, position.quantity,
            position.stop_loss, position.targets,
        )

        return position

    # ──────────────────────── Position Management ─────────────────────
    async def _manage_position(self, position: Position) -> None:
        """
        Continuously monitor a position until it is closed.

        Loops:
          1. Fetch current LTP
          2. Check SL / targets
          3. Check max holding time
          4. Check if bot wants us to close all
        """
        max_hold = self._settings.strategy.max_holding_time_seconds
        start_time = datetime.now(timezone.utc)

        while position.is_open:
            # Check bot state — if emergency, exit immediately
            if self._state.state == BotState.EMERGENCY:
                logger.warning("Emergency stop — closing %s", position.symbol)
                await self._exit_position(position, "emergency")
                break

            # Max holding time
            if max_hold > 0:
                elapsed = (datetime.now(timezone.utc) - start_time).total_seconds()
                if elapsed >= max_hold:
                    logger.info("Max holding time reached for %s", position.symbol)
                    await self._exit_position(position, "timeout", position.current_price)
                    break

            # Fetch LTP
            try:
                ltp = await self._broker.get_ltp(
                    position.symbol, position.exchange
                )
                position.current_price = ltp
            except Exception as exc:
                logger.warning("LTP fetch failed for %s: %s", position.symbol, exc)
                await asyncio.sleep(0.5)
                continue

            # Check stop loss
            if self._sl_hit(position, ltp):
                logger.info("SL hit for %s @ %.2f", position.symbol, ltp)
                await self._exit_position(position, "stop_loss")
                break

            # Check targets
            target_hit = self._target_hit(position, ltp)
            if target_hit:
                logger.info(
                    "Target %.2f hit for %s @ %.2f", target_hit, position.symbol, ltp
                )
                await self._exit_position(position, "target")
                break

            # Trail stop if enabled
            if position.trailing_sl > 0:
                self._update_trailing_sl(position, ltp)

            # Wait before next check (50ms for paper, 300ms for live)
            await asyncio.sleep(0.5)

    def _sl_hit(self, position: Position, ltp: float) -> bool:
        if position.direction == "BUY":
            return ltp <= position.stop_loss
        return ltp >= position.stop_loss

    def _target_hit(self, position: Position, ltp: float) -> Optional[float]:
        """Return the target price that was hit, or None."""
        if position.direction == "BUY":
            for t in position.targets:
                if ltp >= t:
                    return t
        else:
            for t in position.targets:
                if ltp <= t:
                    return t
        return None

    def _update_trailing_sl(self, position: Position, ltp: float) -> None:
        """Move SL in favour as price moves."""
        if position.direction == "BUY":
            new_sl = ltp - position.trailing_sl
            if new_sl > position.stop_loss:
                position.stop_loss = new_sl
        else:
            new_sl = ltp + position.trailing_sl
            if new_sl < position.stop_loss:
                position.stop_loss = new_sl

    # ──────────────────────── Exit ────────────────────────────────────
    async def _exit_position(
        self, position: Position, reason: str, exit_price: Optional[float] = None,
    ) -> None:
        """Close a position and record the trade."""
        # Reverse direction for exit
        exit_dir = "SELL" if position.direction == "BUY" else "BUY"
        price = exit_price or position.current_price

        order = Order(
            signal_id="",
            symbol=position.symbol,
            exchange=position.exchange,
            direction=exit_dir,
            product=position.product,
            order_type="MARKET",
            quantity=position.quantity,
        )

        try:
            filled = await self._broker.place_order(order)
            if filled.is_filled:
                price = filled.average_price
            else:
                logger.warning("Exit order not filled, using LTP")
        except Exception as exc:
            logger.error("Exit order failed, using LTP: %s", exc)

        # Calculate PnL
        if position.direction == "BUY":
            pnl_points = price - position.entry_price
        else:
            pnl_points = position.entry_price - price

        pnl = pnl_points * position.quantity

        # Update position
        position.exit_price = price
        position.pnl = pnl
        position.pnl_points = pnl_points
        position.status = PositionStatus.CLOSED
        position.closed_at = datetime.now(timezone.utc)
        position.exit_order_id = filled.broker_order_id if filled else ""

        # Record trade
        trade = Trade(
            symbol=position.symbol,
            direction=position.direction,
            entry_price=position.entry_price,
            exit_price=price,
            quantity=position.quantity,
            pnl=pnl,
            pnl_points=pnl_points,
            entry_time=position.opened_at,
            exit_time=position.closed_at,
            exit_reason=reason,
        )

        self._risk.record_trade(trade)
        self._risk.decrement_positions()

        # Remove from active
        self._active_positions.pop(position.symbol, None)

        logger.info(
            "EXIT %s %s | Entry: %.2f Exit: %.2f | PnL: ₹%.2f (%+.1f pts) | Reason: %s | "
            "Daily PnL: ₹%.2f | Trades: %d | Win Rate: %.1f%%",
            position.symbol, position.direction,
            position.entry_price, price, pnl, pnl_points, reason,
            self._risk.daily_pnl, self._risk.trade_count,
            self._risk.stats.win_rate,
        )

    # ──────────────────────── Manual Exit ─────────────────────────────
    async def exit_trade(self, symbol: str) -> bool:
        """Manually exit a specific trade."""
        pos = self._active_positions.get(symbol.upper())
        if pos is None:
            logger.warning("No active position for %s", symbol)
            return False
        await self._exit_position(pos, "manual")
        return True

    async def exit_all_trades(self) -> int:
        """Exit all open positions. Returns count closed."""
        symbols = list(self._active_positions.keys())
        count = 0
        for sym in symbols:
            if await self.exit_trade(sym):
                count += 1
        return count

    async def emergency_exit_all(self) -> int:
        """Emergency exit — close everything immediately."""
        logger.critical("EMERGENCY — closing all positions NOW")
        return await self.exit_all_trades()

    # ──────────────────────── Query ───────────────────────────────────
    @property
    def active_symbols(self) -> list[str]:
        return list(self._active_positions.keys())

    @property
    def position_count(self) -> int:
        return len(self._active_positions)

    def get_position(self, symbol: str) -> Optional[Position]:
        return self._active_positions.get(symbol.upper())
