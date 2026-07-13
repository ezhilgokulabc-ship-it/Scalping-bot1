"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Dhan Broker
──────────────────────────────────────────────────────────────────────
Production broker adapter for Dhan API v2.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from ..config import get_settings
from ..core.models import Order, OrderStatus, Position, PositionStatus
from ..core.exceptions import (
    BrokerConnectionError, BrokerAuthError,
    OrderRejectedError, OrderPlacementError, MarketDataError, BrokerError,
)
from .base import BaseBroker, Quote, Instrument, MarginInfo

logger = logging.getLogger(__name__)

try:
    from dhanhq import dhanhq
    DHAN_AVAILABLE = True
except ImportError:
    DHAN_AVAILABLE = False
    logger.warning("dhanhq package not installed — Dhan broker unavailable")


class DhanBroker(BaseBroker):
    """
    Dhan API broker adapter.

    Requires:
    - DHAN_CLIENT_ID    (env)
    - DHAN_ACCESS_TOKEN (env)
    """

    name = "dhan"

    def __init__(self) -> None:
        if not DHAN_AVAILABLE:
            raise ImportError(
                "dhanhq package required. Install: pip install dhanhq"
            )
        settings = get_settings()
        self._client_id = settings.broker.dhan_client_id
        self._access_token = settings.broker.dhan_access_token
        self._dhan: Optional[dhanhq] = None
        self._connected: bool = False

    # ──────────────────────── Connection ──────────────────────────────
    async def connect(self) -> None:
        try:
            if not self._client_id or not self._access_token:
                raise BrokerAuthError(
                    "DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN required"
                )

            self._dhan = dhanhq(
                client_id=self._client_id,
                access_token=self._access_token,
            )
            self._connected = True
            logger.info("Dhan connected — client: %s", self._client_id)
        except Exception as exc:
            raise BrokerConnectionError(f"Dhan connection failed: {exc}") from exc

    async def disconnect(self) -> None:
        self._dhan = None
        self._connected = False
        logger.info("Dhan disconnected")

    async def is_connected(self) -> bool:
        return self._connected and self._dhan is not None

    # ──────────────────────── Market Data ─────────────────────────────
    async def get_quote(self, symbol: str, exchange: str) -> Quote:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            # Dhan uses security_id — we pass symbol; in production you'd
            # maintain a symbol→security_id mapping
            resp = await asyncio.to_thread(
                self._dhan.get_market_quote, symbol.upper()
            )
            return Quote(
                symbol=symbol.upper(),
                ltp=resp.get("LTP", 0) if isinstance(resp, dict) else 0,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            raise MarketDataError(f"Dhan quote failed: {exc}") from exc

    async def get_ltp(self, symbol: str, exchange: str) -> float:
        q = await self.get_quote(symbol, exchange)
        return q.ltp

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument:
        return Instrument(
            symbol=symbol.upper(),
            exchange=exchange or "NFO",
            token=0,
            lot_size=25,
        )

    # ──────────────────────── Orders ──────────────────────────────────
    async def place_order(self, order: Order) -> Order:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            resp = await asyncio.to_thread(
                self._dhan.place_order,
                security_id=symbol_to_security_id(order.symbol),
                exchange_segment=order.exchange or "NFO",
                transaction_type=order.direction,
                quantity=order.quantity,
                order_type=order.order_type,
                product_type=order.product,
                price=order.price or 0,
                trigger_price=order.trigger_price or 0,
            )

            order.broker_order_id = str(resp.get("orderId", ""))
            order.status = OrderStatus.OPEN
            order.updated_at = datetime.now(timezone.utc)
            return order

        except Exception as exc:
            raise OrderPlacementError(f"Dhan order failed: {exc}") from exc

    async def modify_order(
        self, broker_order_id: str, new_price: float,
        new_trigger_price: Optional[float] = None,
    ) -> Order:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            await asyncio.to_thread(
                self._dhan.modify_order,
                order_id=broker_order_id,
                price=new_price,
                trigger_price=new_trigger_price or 0,
            )
            return await self.get_order_status(broker_order_id)
        except Exception as exc:
            raise OrderPlacementError(f"Dhan modify failed: {exc}") from exc

    async def cancel_order(self, broker_order_id: str) -> bool:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            await asyncio.to_thread(
                self._dhan.cancel_order, order_id=broker_order_id
            )
            return True
        except Exception:
            return False

    async def get_order_status(self, broker_order_id: str) -> Order:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            resp = await asyncio.to_thread(
                self._dhan.get_order_by_id, broker_order_id
            )
            return Order(
                broker_order_id=broker_order_id,
                symbol=resp.get("tradingSymbol", ""),
                exchange=resp.get("exchangeSegment", ""),
                direction=resp.get("transactionType", "BUY"),
                product=resp.get("productType", "MIS"),
                quantity=resp.get("quantity", 0),
                price=resp.get("price", 0),
                status=self._map_status(resp.get("orderStatus", "")),
                filled_quantity=resp.get("filledQuantity", 0),
                average_price=resp.get("averagePrice", 0),
                signal_id="",
            )
        except Exception as exc:
            raise BrokerError(f"Dhan order status failed: {exc}") from exc

    # ──────────────────────── Positions ───────────────────────────────
    async def get_positions(self) -> list[Position]:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            resp = await asyncio.to_thread(self._dhan.get_positions)
            positions: list[Position] = []
            for item in resp if isinstance(resp, list) else []:
                positions.append(Position(
                    symbol=item.get("tradingSymbol", ""),
                    exchange=item.get("exchangeSegment", ""),
                    direction=item.get("positionType", "BUY"),
                    product=item.get("productType", "MIS"),
                    quantity=item.get("quantity", 0),
                    entry_price=item.get("averagePrice", 0),
                    current_price=item.get("lastPrice", 0),
                    pnl=item.get("unrealizedProfit", 0),
                ))
            return positions
        except Exception as exc:
            raise MarketDataError(f"Dhan position fetch failed: {exc}") from exc

    async def get_position(self, symbol: str) -> Optional[Position]:
        positions = await self.get_positions()
        for p in positions:
            if p.symbol.upper() == symbol.upper():
                return p
        return None

    # ──────────────────────── Account ─────────────────────────────────
    async def get_margins(self) -> MarginInfo:
        if not self._dhan:
            raise BrokerConnectionError("Not connected")
        try:
            resp = await asyncio.to_thread(self._dhan.get_fund_limits)
            return MarginInfo(
                symbol="TOTAL",
                total_margin=resp.get("availabelBalance", 0),
                span_margin=0,
                exposure_margin=0,
            )
        except Exception as exc:
            raise MarketDataError(f"Dhan margin fetch failed: {exc}") from exc

    async def get_account_balance(self) -> float:
        margins = await self.get_margins()
        return margins.total_margin

    # ──────────────────────── Helpers ─────────────────────────────────
    @staticmethod
    def _map_status(dhan_status: str) -> OrderStatus:
        mapping = {
            "TRANSIT": OrderStatus.PENDING,
            "PENDING": OrderStatus.OPEN,
            "EXECUTED": OrderStatus.COMPLETE,
            "CANCELLED": OrderStatus.CANCELLED,
            "REJECTED": OrderStatus.REJECTED,
        }
        return mapping.get(dhan_status.upper(), OrderStatus.PENDING)


def symbol_to_security_id(symbol: str) -> str:
    """
    Convert a trading symbol to a Dhan security_id.

    In production, maintain a proper symbol→security_id mapping.
    This is a placeholder that returns the symbol itself.
    """
    return symbol.upper()
