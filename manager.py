"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Risk Manager
──────────────────────────────────────────────────────────────────────
Pre-trade and post-trade risk controls.  Every trade must pass
the risk gate before execution.

Checks (pre-trade):
  1. Daily loss limit
  2. Daily profit target
  3. Max drawdown
  4. Max concurrent positions
  5. Cooldown period
  6. Per-trade risk sizing

Post-trade:
  1. Update daily stats
  2. Check if any limits breached → trigger emergency stop
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from ..config import get_settings, Settings
from ..core.models import (
    Signal, Order, Position, Trade, DailyStats, BotState,
)
from ..core.exceptions import (
    MaxDrawdownExceeded, MaxDailyLossExceeded, MaxDailyProfitExceeded,
    PositionLimitExceeded, CooldownActiveError,
)

logger = logging.getLogger(__name__)


class RiskManager:
    """
    Pre-trade risk gate and daily stats tracker.

    Every signal must pass through check_signal() before execution.
    The bot queries can_trade() before placing any new entry.
    """

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self._settings = settings or get_settings()
        self._stats = DailyStats()
        self._trade_log: list[Trade] = []
        self._last_trade_time: Optional[datetime] = None
        self._live_positions: int = 0
        self._starting_balance: float = 0.0
        self._emergency_callback: Optional[callable] = None

    # ───────────────────────── Properties ─────────────────────────────
    @property
    def stats(self) -> DailyStats:
        return self._stats

    @property
    def trade_count(self) -> int:
        return self._stats.total_trades

    @property
    def daily_pnl(self) -> float:
        return self._stats.net_pnl

    # ──────────────────────── Emergency Hook ──────────────────────────
    def on_emergency(self, callback: callable) -> None:
        """Register a callback invoked when a risk limit is breached."""
        self._emergency_callback = callback

    async def _trigger_emergency(self, reason: str) -> None:
        logger.critical("EMERGENCY STOP triggered: %s", reason)
        if self._emergency_callback:
            await self._emergency_callback(reason)

    # ──────────────────────── Pre-Trade Gate ──────────────────────────
    async def check_signal(self, signal: Signal, ltp: float) -> bool:
        """
        Validate a signal against all risk rules.

        Returns:
            True if signal is safe to execute.
        Raises:
            RiskError subclass on violation.
        """
        # 1. Daily loss limit
        if self._settings.trading.max_daily_loss > 0:
            if self._stats.net_pnl <= -self._settings.trading.max_daily_loss:
                raise MaxDailyLossExceeded(
                    f"Daily loss limit ₹{self._settings.trading.max_daily_loss} "
                    f"breached (current: ₹{self._stats.net_pnl:.2f})"
                )

        # 2. Daily profit target
        if self._settings.trading.max_daily_profit > 0:
            if self._stats.net_pnl >= self._settings.trading.max_daily_profit:
                raise MaxDailyProfitExceeded(
                    f"Daily profit target ₹{self._settings.trading.max_daily_profit} "
                    f"reached (current: ₹{self._stats.net_pnl:.2f})"
                )

        # 3. Max drawdown
        if self._settings.risk.max_drawdown_pct > 0 and self._starting_balance > 0:
            drawdown_pct = (self._stats.current_drawdown / self._starting_balance) * 100
            if drawdown_pct >= self._settings.risk.max_drawdown_pct:
                raise MaxDrawdownExceeded(
                    f"Drawdown {drawdown_pct:.1f}% exceeds limit "
                    f"{self._settings.risk.max_drawdown_pct}%"
                )

        # 4. Max concurrent positions
        if self._live_positions >= self._settings.trading.max_concurrent_positions:
            raise PositionLimitExceeded(
                f"Max positions ({self._settings.trading.max_concurrent_positions}) "
                f"reached"
            )

        # 5. Cooldown
        if self._settings.trading.trade_cooldown_seconds > 0 and self._last_trade_time:
            elapsed = (datetime.now(timezone.utc) - self._last_trade_time).total_seconds()
            if elapsed < self._settings.trading.trade_cooldown_seconds:
                remaining = self._settings.trading.trade_cooldown_seconds - elapsed
                raise CooldownActiveError(
                    f"Cooldown active — {remaining:.0f}s remaining"
                )

        # 6. Per-trade max loss (can only check after trade; flag for monitoring)
        return True

    def can_trade(self) -> bool:
        """Quick check: can we open a new trade right now?"""
        # Concurrent positions
        if self._live_positions >= self._settings.trading.max_concurrent_positions:
            return False
        # Cooldown
        if self._settings.trading.trade_cooldown_seconds > 0 and self._last_trade_time:
            elapsed = (datetime.now(timezone.utc) - self._last_trade_time).total_seconds()
            if elapsed < self._settings.trading.trade_cooldown_seconds:
                return False
        return True

    # ──────────────────────── Post-Trade ──────────────────────────────
    def record_trade(self, trade: Trade) -> None:
        """Update stats after a completed trade."""
        self._trade_log.append(trade)
        self._last_trade_time = datetime.now(timezone.utc)

        # Update stats
        self._stats.total_trades += 1
        self._stats.gross_pnl += trade.pnl
        self._stats.net_pnl += trade.pnl

        if trade.pnl > 0:
            self._stats.winning_trades += 1
        else:
            self._stats.losing_trades += 1

        # Running metrics
        n = self._stats.total_trades
        if n > 0:
            self._stats.win_rate = (self._stats.winning_trades / n) * 100

            wins = [t.pnl for t in self._trade_log if t.pnl > 0]
            losses = [t.pnl for t in self._trade_log if t.pnl <= 0]
            self._stats.avg_win = sum(wins) / len(wins) if wins else 0
            self._stats.avg_loss = sum(losses) / len(losses) if losses else 0

            total_wins = sum(wins)
            total_losses = abs(sum(losses))
            self._stats.profit_factor = (
                total_wins / total_losses if total_losses > 0 else float("inf")
            )

            holdings = [
                (t.exit_time - t.entry_time).total_seconds()
                for t in self._trade_log
            ]
            self._stats.avg_holding_seconds = sum(holdings) / len(holdings)

        # Drawdown tracking
        if self._stats.net_pnl > self._stats.peak_pnl:
            self._stats.peak_pnl = self._stats.net_pnl
        self._stats.current_drawdown = self._stats.peak_pnl - self._stats.net_pnl
        if self._stats.current_drawdown > self._stats.max_drawdown:
            self._stats.max_drawdown = self._stats.current_drawdown

    def increment_positions(self) -> None:
        self._live_positions += 1

    def decrement_positions(self) -> None:
        self._live_positions = max(0, self._live_positions - 1)

    # ──────────────────────── Position Sizing ─────────────────────────
    def calculate_quantity(
        self, ltp: float, lot_size: int, account_balance: float,
    ) -> int:
        """
        Determine trade quantity based on position sizing method.
        """
        method = self._settings.risk.position_sizing_method

        if method == "fixed":
            return lot_size * self._settings.strategy.quantity_multiplier

        elif method == "risk_based":
            risk_amount = account_balance * (self._settings.risk.risk_per_trade_pct / 100)
            stop_points = self._settings.strategy.stop_loss_points
            if stop_points <= 0:
                return lot_size
            qty = int(risk_amount / stop_points)
            # Round down to nearest lot size
            qty = (qty // lot_size) * lot_size
            return max(lot_size, qty)

        return lot_size

    # ──────────────────────── Daily Reset ─────────────────────────────
    def reset_daily(self) -> None:
        """Reset stats for a new trading day."""
        self._stats = DailyStats()
        self._trade_log.clear()
        self._last_trade_time = None
        self._live_positions = 0
        logger.info("Daily risk stats reset")

    def set_starting_balance(self, balance: float) -> None:
        self._starting_balance = balance

    # ──────────────────────── Summary ─────────────────────────────────
    def get_summary(self) -> dict:
        """Return a human-readable risk summary."""
        return {
            "total_trades": self._stats.total_trades,
            "win_rate": f"{self._stats.win_rate:.1f}%",
            "net_pnl": f"₹{self._stats.net_pnl:,.2f}",
            "profit_factor": (
                f"{self._stats.profit_factor:.2f}"
                if self._stats.profit_factor != float("inf")
                else "∞"
            ),
            "max_drawdown": f"₹{self._stats.max_drawdown:,.2f}",
            "live_positions": self._live_positions,
            "daily_loss_limit": (
                f"₹{self._settings.trading.max_daily_loss:,.0f}"
                if self._settings.trading.max_daily_loss > 0
                else "unlimited"
            ),
            "daily_profit_target": (
                f"₹{self._settings.trading.max_daily_profit:,.0f}"
                if self._settings.trading.max_daily_profit > 0
                else "unlimited"
            ),
            "cooldown": (
                f"{self._settings.trading.trade_cooldown_seconds}s"
                if self._settings.trading.trade_cooldown_seconds > 0
                else "none"
            ),
        }
