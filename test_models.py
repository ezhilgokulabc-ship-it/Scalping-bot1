"""
Tests for core data models.
"""

import pytest
from pydantic import ValidationError

from src.core.models import Signal, Order, Position, Trade, DailyStats
from src.core.models import OrderStatus, PositionStatus, SignalSource


class TestSignal:
    def test_valid_signal(self):
        s = Signal(symbol="NIFTY25APRFUT", direction="BUY")
        assert s.symbol == "NIFTY25APRFUT"
        assert s.direction == "BUY"
        assert s.source == SignalSource.TRADINGVIEW
        assert s.exchange == "NFO"
        assert s.product == "MIS"
        assert s.id.startswith("sig-")

    def test_symbol_uppercased(self):
        s = Signal(symbol="nifty25aprfut", direction="SELL")
        assert s.symbol == "NIFTY25APRFUT"

    def test_invalid_direction(self):
        with pytest.raises(ValidationError):
            Signal(symbol="NIFTY", direction="HOLD")

    def test_empty_symbol(self):
        with pytest.raises(ValidationError):
            Signal(symbol="", direction="BUY")


class TestOrder:
    def test_order_defaults(self):
        o = Order(
            signal_id="sig-abc",
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=25,
        )
        assert o.status == OrderStatus.PENDING
        assert o.filled_quantity == 0
        assert o.id.startswith("ord-")

    def test_is_filled(self):
        o = Order(
            signal_id="sig-abc",
            symbol="NIFTY", exchange="NFO",
            direction="BUY", product="MIS", quantity=25,
            status=OrderStatus.COMPLETE, filled_quantity=25,
        )
        assert o.is_filled


class TestPosition:
    def test_position_creation(self):
        p = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=75,
            entry_price=22450.0,
        )
        assert p.is_open
        assert p.pnl == 0.0

    def test_closed_position(self):
        p = Position(
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=75,
            entry_price=22450.0, status=PositionStatus.CLOSED,
        )
        assert not p.is_open


class TestTrade:
    def test_trade_creation(self):
        t = Trade(
            symbol="NIFTY25APRFUT", direction="BUY",
            entry_price=22450.0, exit_price=22455.0,
            quantity=75, pnl=375.0, pnl_points=5.0,
            entry_time="2026-01-01T10:00:00",
            exit_time="2026-01-01T10:03:00",
            exit_reason="target",
        )
        assert t.pnl == 375.0
        assert t.pnl_points == 5.0
        assert t.exit_reason == "target"


class TestDailyStats:
    def test_defaults(self):
        ds = DailyStats()
        assert ds.total_trades == 0
        assert ds.win_rate == 0.0
        assert ds.net_pnl == 0.0
