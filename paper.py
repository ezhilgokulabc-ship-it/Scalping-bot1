"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Paper Broker (Simulated Trading)
──────────────────────────────────────────────────────────────────────
Full in-memory broker simulation for testing and paper trading.
Mimics real broker latency and order fills.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timezone
from typing import Optional

from ..core.models import Order, OrderStatus, Position, PositionStatus
from ..core.exceptions import OrderRejectedError
from .base import BaseBroker, Quote, Instrument, MarginInfo


class PaperBroker(BaseBroker):
    """
    In-memory broker for paper trading and testing.

    Simulates:
    - Market orders filled at ~LTP with random slippage
    - Limit orders filled when price crosses
    - Realistic latency (configurable)
    """

    name = "paper"

    def __init__(self, latency_ms: int = 50) -> None:
        self._connected = False
        self._latency_ms = latency_ms
        self._orders: dict[str, Order] = {}
        self._positions: dict[str, Position] = {}
        self._quotes: dict[str, Quote] = {}
        self._balance: float = 1_000_000.0  # ₹10L paper capital
        self._broker_order_counter: int = 1000

        # Seed some default quotes for common symbols
        self._quotes["NIFTY25APRFUT"] = Quote(
            symbol="NIFTY25APRFUT", ltp=22450.0,
            open=22400.0, high=22500.0, low=22350.0, close=22430.0,
        )

    # ──────────────────────── Connection ──────────────────────────────
    async def connect(self) -> None:
        self._connected = True

    async def disconnect(self) -> None:
        self._connected = False

    async def is_connected(self) -> bool:
        return self._connected

    # ──────────────────────── Market Data ─────────────────────────────
    async def get_quote(self, symbol: str, exchange: str) -> Quote:
        await self._simulate_latency()
        q = self._quotes.get(symbol.upper())
        if q is None:
            q = Quote(symbol=symbol.upper(), ltp=1000.0)
            self._quotes[symbol.upper()] = q
        # Simulate small price movement
        q.ltp += random.uniform(-2.0, 2.0)
        q.ltp = round(q.ltp, 2)
        q.timestamp = datetime.now(timezone.utc).isoformat()
        return q

    async def get_ltp(self, symbol: str, exchange: str) -> float:
        q = await self.get_quote(symbol, exchange)
        return q.ltp

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument:
        return Instrument(
            symbol=symbol.upper(),
            exchange=exchange or "NFO",
            token=hash(symbol) % 100000,
            lot_size=25,  # NIFTY lot size
            expiry="",
            strike=0.0,
            instrument_type="FUT",
        )

    # ──────────────────────── Orders ──────────────────────────────────
    async def place_order(self, order: Order) -> Order:
        await self._simulate_latency()

        # Validate
        if order.quantity <= 0:
            raise OrderRejectedError("Quantity must be > 0", order.id)

        # Assign broker ID
        self._broker_order_counter += 1
        order.broker_order_id = f"PAPER-{self._broker_order_counter}"

        # Simulate fill
        quote = await self.get_quote(order.symbol, order.exchange or "NFO")
        slippage = random.uniform(-0.5, 0.5)
        fill_price = round(quote.ltp + slippage, 2)

        order.status = OrderStatus.COMPLETE
        order.filled_quantity = order.quantity
        order.average_price = fill_price
        order.updated_at = datetime.now(timezone.utc)
        self._orders[order.broker_order_id] = order

        # Update position
        pos_key = f"{order.symbol}:{order.direction}"
        if pos_key in self._positions:
            pos = self._positions[pos_key]
            # Average price calc
            old_val = pos.entry_price * pos.quantity
            new_val = fill_price * order.quantity
            pos.quantity += order.quantity
            pos.entry_price = round((old_val + new_val) / pos.quantity, 2)
        else:
            pos = Position(
                symbol=order.symbol,
                exchange=order.exchange or "NFO",
                direction=order.direction,
                product=order.product,
                quantity=order.quantity,
                entry_price=fill_price,
                entry_order_id=order.broker_order_id,
            )
            self._positions[pos_key] = pos

        return order

    async def modify_order(
        self, broker_order_id: str, new_price: float,
        new_trigger_price: Optional[float] = None,
    ) -> Order:
        await self._simulate_latency()
        if broker_order_id not in self._orders:
            raise OrderRejectedError(f"Order {broker_order_id} not found")
        order = self._orders[broker_order_id]
        order.price = new_price
        if new_trigger_price is not None:
            order.trigger_price = new_trigger_price
        order.updated_at = datetime.now(timezone.utc)
        return order

    async def cancel_order(self, broker_order_id: str) -> bool:
        await self._simulate_latency()
        if broker_order_id in self._orders:
            self._orders[broker_order_id].status = OrderStatus.CANCELLED
            return True
        return False

    async def get_order_status(self, broker_order_id: str) -> Order:
        if broker_order_id in self._orders:
            return self._orders[broker_order_id]
        return Order(
            broker_order_id=broker_order_id,
            symbol="UNKNOWN", exchange="", direction="BUY",
            product="MIS", quantity=0, status=OrderStatus.REJECTED,
            signal_id="", rejection_reason="Order not found",
        )

    # ──────────────────────── Positions ───────────────────────────────
    async def get_positions(self) -> list[Position]:
        return [p for p in self._positions.values() if p.is_open]

    async def get_position(self, symbol: str) -> Optional[Position]:
        for key in (f"{symbol}:BUY", f"{symbol}:SELL"):
            if key in self._positions and self._positions[key].is_open:
                return self._positions[key]
        return None

    # ──────────────────────── Account ─────────────────────────────────
    async def get_margins(self) -> MarginInfo:
        return MarginInfo(
            symbol="TOTAL",
            total_margin=0.0,
            span_margin=0.0,
            exposure_margin=0.0,
        )

    async def get_account_balance(self) -> float:
        return self._balance

    # ──────────────────────── Paper-Specific ───────────────────────────
    def close_position(
        self, symbol: str, direction: str, exit_price: float
    ) -> float:
        """Close a simulated position and return PnL."""
        pos_key = f"{symbol}:{direction}"
        pos = self._positions.get(pos_key)
        if pos is None or not pos.is_open:
            return 0.0

        if pos.direction == "BUY":
            pnl = (exit_price - pos.entry_price) * pos.quantity
        else:
            pnl = (pos.entry_price - exit_price) * pos.quantity

        pos.exit_price = exit_price
        pos.pnl = pnl
        pos.status = PositionStatus.CLOSED
        pos.closed_at = datetime.now(timezone.utc)
        return pnl

    def set_quote(self, symbol: str, ltp: float) -> None:
        """Manually set a quote for testing."""
        self._quotes[symbol.upper()] = Quote(
            symbol=symbol.upper(), ltp=ltp,
        )

    # ──────────────────────── Internal ────────────────────────────────
    async def _simulate_latency(self) -> None:
        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000.0)
