"""
Scalping strategy tests.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from src.strategies.scalping import ScalpingStrategy
from src.core.models import Signal, Position, BotState
from src.core.state_machine import StateMachine
from src.brokers.paper import PaperBroker
from src.risk.manager import RiskManager
from src.config import Settings


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def state_machine():
    sm = StateMachine()
    sm.start()  # Start in ACTIVE for tests
    return sm


@pytest.fixture
def broker():
    return PaperBroker(latency_ms=0)


@pytest.fixture
def risk(settings):
    return RiskManager(settings)


@pytest.fixture
def strategy(broker, risk, state_machine):
    return ScalpingStrategy(broker, risk, state_machine)


class TestScalpingStrategy:
    @pytest.mark.asyncio
    async def test_sl_hit_buy(self, strategy):
        pos = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=75,
            entry_price=22450.0, stop_loss=22447.0,
        )
        assert strategy._sl_hit(pos, 22447.0) is True
        assert strategy._sl_hit(pos, 22446.99) is True   # below SL
        assert strategy._sl_hit(pos, 22448.0) is False   # above SL

    @pytest.mark.asyncio
    async def test_sl_hit_sell(self, strategy):
        pos = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="SELL", product="MIS", quantity=75,
            entry_price=22450.0, stop_loss=22453.0,
        )
        assert strategy._sl_hit(pos, 22453.0) is True
        assert strategy._sl_hit(pos, 22453.01) is True   # above SL
        assert strategy._sl_hit(pos, 22452.0) is False   # below SL

    @pytest.mark.asyncio
    async def test_target_hit_buy(self, strategy):
        pos = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=75,
            entry_price=22450.0, targets=[22453.0, 22454.0, 22455.0],
        )
        assert strategy._target_hit(pos, 22453.0) == 22453.0
        # When price exceeds all targets, the first target hit is the lowest one
        assert strategy._target_hit(pos, 22455.0) == 22453.0
        assert strategy._target_hit(pos, 22452.0) is None

    @pytest.mark.asyncio
    async def test_target_hit_sell(self, strategy):
        pos = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="SELL", product="MIS", quantity=75,
            entry_price=22450.0, targets=[22447.0, 22446.0, 22445.0],
        )
        assert strategy._target_hit(pos, 22447.0) == 22447.0
        # When price falls below all targets, the first target hit is the highest one
        assert strategy._target_hit(pos, 22445.0) == 22447.0
        assert strategy._target_hit(pos, 22448.0) is None

    @pytest.mark.asyncio
    async def test_trailing_sl_buy(self, strategy):
        pos = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=75,
            entry_price=22450.0, stop_loss=22447.0, trailing_sl=3.0,
        )
        # Price moves up
        strategy._update_trailing_sl(pos, 22455.0)
        assert pos.stop_loss == 22452.0  # 22455 - 3

        # Price moves further up
        strategy._update_trailing_sl(pos, 22460.0)
        assert pos.stop_loss == 22457.0  # 22460 - 3

        # Price drops but SL doesn't move down
        strategy._update_trailing_sl(pos, 22458.0)
        assert pos.stop_loss == 22457.0  # stays at highest

    @pytest.mark.asyncio
    async def test_trailing_sl_sell(self, strategy):
        pos = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="SELL", product="MIS", quantity=75,
            entry_price=22450.0, stop_loss=22453.0, trailing_sl=3.0,
        )
        # Price moves down
        strategy._update_trailing_sl(pos, 22445.0)
        assert pos.stop_loss == 22448.0  # 22445 + 3

        # Price moves further down
        strategy._update_trailing_sl(pos, 22440.0)
        assert pos.stop_loss == 22443.0  # 22440 + 3

    @pytest.mark.asyncio
    async def test_signal_ignored_when_not_active(self, strategy, state_machine):
        state_machine.pause()
        result = await strategy.on_signal(
            Signal(symbol="NIFTY25APRFUT", direction="BUY")
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_exit_all(self, strategy):
        # No positions initially
        count = await strategy.exit_all_trades()
        assert count == 0

    @pytest.mark.asyncio
    async def test_active_symbols(self, strategy):
        assert strategy.active_symbols == []
        assert strategy.position_count == 0
