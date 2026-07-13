"""
Tests for the Paper Broker.
"""

import pytest
import asyncio

from src.brokers.paper import PaperBroker
from src.core.models import Order, OrderStatus
from src.core.exceptions import OrderRejectedError


@pytest.mark.asyncio
class TestPaperBroker:
    async def test_connect(self):
        broker = PaperBroker()
        await broker.connect()
        assert await broker.is_connected()

    async def test_disconnect(self):
        broker = PaperBroker()
        await broker.disconnect()
        assert not await broker.is_connected()

    async def test_get_quote(self):
        broker = PaperBroker()
        q = await broker.get_quote("NIFTY25APRFUT", "NFO")
        assert q.symbol == "NIFTY25APRFUT"
        assert q.ltp > 0

    async def test_get_ltp(self):
        broker = PaperBroker()
        ltp = await broker.get_ltp("NIFTY25APRFUT", "NFO")
        assert isinstance(ltp, float)
        assert ltp > 0

    async def test_place_order(self):
        broker = PaperBroker()
        await broker.connect()

        order = Order(
            signal_id="sig-test",
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=25,
        )

        filled = await broker.place_order(order)
        assert filled.is_filled
        assert filled.status == OrderStatus.COMPLETE
        assert filled.broker_order_id is not None
        assert filled.average_price > 0

    async def test_place_order_rejects_zero_quantity(self):
        """Pydantic enforces quantity > 0 at the model level."""
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            Order(
                signal_id="sig-test",
                symbol="NIFTY", exchange="NFO",
                direction="BUY", product="MIS", quantity=0,
            )

    async def test_cancel_order(self):
        broker = PaperBroker()
        await broker.connect()

        order = Order(
            signal_id="sig-test",
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=25,
        )
        filled = await broker.place_order(order)

        ok = await broker.cancel_order(filled.broker_order_id)
        # Paper broker fills immediately then cancels
        assert ok

    async def test_get_positions(self):
        broker = PaperBroker()
        await broker.connect()

        order = Order(
            signal_id="sig-test",
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=25,
        )
        await broker.place_order(order)

        positions = await broker.get_positions()
        assert len(positions) == 1
        assert positions[0].symbol == "NIFTY25APRFUT"
        assert positions[0].direction == "BUY"
        assert positions[0].quantity == 25

    async def test_close_position(self):
        broker = PaperBroker()
        await broker.connect()

        order = Order(
            signal_id="sig-test",
            symbol="NIFTY25APRFUT", exchange="NFO",
            direction="BUY", product="MIS", quantity=75,
        )
        await broker.place_order(order)

        pnl = broker.close_position("NIFTY25APRFUT", "BUY", 22455.0)
        assert pnl != 0  # PnL should be non-zero since we entered at ~LTP

    async def test_get_instrument(self):
        broker = PaperBroker()
        inst = await broker.get_instrument("NIFTY25APRFUT", "NFO")
        assert inst.symbol == "NIFTY25APRFUT"
        assert inst.lot_size == 25

    async def test_get_account_balance(self):
        broker = PaperBroker()
        balance = await broker.get_account_balance()
        assert balance == 1_000_000.0
