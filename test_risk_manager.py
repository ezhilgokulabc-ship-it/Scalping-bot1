"""
Tests for the Risk Manager.
"""

import pytest

from src.risk.manager import RiskManager
from src.core.models import Signal, Trade
from src.core.exceptions import (
    MaxDailyLossExceeded, MaxDailyProfitExceeded,
    PositionLimitExceeded, CooldownActiveError,
)
from src.config import Settings


@pytest.fixture
def risk():
    settings = Settings()
    return RiskManager(settings)


class TestRiskManager:
    def test_initial_state(self, risk):
        assert risk.trade_count == 0
        assert risk.daily_pnl == 0.0

    def test_signal_passes(self, risk):
        ok = asyncio_run(risk.check_signal(
            Signal(symbol="NIFTY25APRFUT", direction="BUY"),
            22450.0,
        ))
        assert ok is True

    def test_signal_exceeds_concurrent_positions(self, risk):
        for _ in range(3):
            risk.increment_positions()
        with pytest.raises(PositionLimitExceeded):
            asyncio_run(risk.check_signal(
                Signal(symbol="NIFTY25APRFUT", direction="BUY"),
                22450.0,
            ))

    def test_signal_max_daily_loss(self, risk):
        # Simulate reaching max daily loss
        risk._stats.net_pnl = -20000.0  # exceeds 10000 default
        with pytest.raises(MaxDailyLossExceeded):
            asyncio_run(risk.check_signal(
                Signal(symbol="NIFTY25APRFUT", direction="BUY"),
                22450.0,
            ))

    def test_signal_max_daily_profit(self, risk):
        risk._stats.net_pnl = 30000.0  # exceeds 25000 default
        with pytest.raises(MaxDailyProfitExceeded):
            asyncio_run(risk.check_signal(
                Signal(symbol="NIFTY25APRFUT", direction="BUY"),
                22450.0,
            ))

    def test_record_winning_trade(self, risk):
        t = Trade(
            symbol="NIFTY25APRFUT", direction="BUY",
            entry_price=22450.0, exit_price=22455.0,
            quantity=75, pnl=375.0, pnl_points=5.0,
            entry_time="2026-01-01T10:00:00",
            exit_time="2026-01-01T10:03:00",
            exit_reason="target",
        )
        risk.record_trade(t)
        assert risk.trade_count == 1
        assert risk.daily_pnl == 375.0
        assert risk.stats.winning_trades == 1
        assert risk.stats.win_rate == 100.0

    def test_record_losing_trade(self, risk):
        t = Trade(
            symbol="NIFTY25APRFUT", direction="BUY",
            entry_price=22450.0, exit_price=22447.0,
            quantity=75, pnl=-225.0, pnl_points=-3.0,
            entry_time="2026-01-01T10:00:00",
            exit_time="2026-01-01T10:02:00",
            exit_reason="stop_loss",
        )
        risk.record_trade(t)
        assert risk.trade_count == 1
        assert risk.daily_pnl == -225.0
        assert risk.stats.losing_trades == 1
        assert risk.stats.win_rate == 0.0

    def test_reset_daily(self, risk):
        t = Trade(
            symbol="NIFTY25APRFUT", direction="BUY",
            entry_price=22450.0, exit_price=22455.0,
            quantity=75, pnl=375.0, pnl_points=5.0,
            entry_time="2026-01-01T10:00:00",
            exit_time="2026-01-01T10:03:00",
            exit_reason="target",
        )
        risk.record_trade(t)
        risk.reset_daily()
        assert risk.trade_count == 0
        assert risk.daily_pnl == 0.0

    def test_calculate_quantity_fixed(self, risk):
        qty = risk.calculate_quantity(ltp=22450.0, lot_size=25, account_balance=1_000_000)
        assert qty == 25  # lot_size * multiplier(1)

    def test_calculate_quantity_risk_based(self, risk):
        risk._settings.risk.position_sizing_method = "risk_based"
        # risk_per_trade_pct=1% of 1M = 10000, SL=3pts → 10000/3 ≈ 3333
        # lot_size=25 → round down to nearest lot → 3325
        qty = risk.calculate_quantity(ltp=22450.0, lot_size=25, account_balance=1_000_000)
        assert qty == 3325  # (10000/3)//25 * 25


def asyncio_run(coro):
    import asyncio
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    if loop.is_running():
        import nest_asyncio
        nest_asyncio.apply()
        return loop.run_until_complete(coro)
    return loop.run_until_complete(coro)
