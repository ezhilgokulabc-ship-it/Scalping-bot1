"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Zerodha Kite Connect Broker
──────────────────────────────────────────────────────────────────────
Production broker adapter for Zerodha via Kite Connect APIs.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from kiteconnect import KiteConnect, KiteTicker

from ..config import get_settings
from ..core.models import Order, OrderStatus, Position, PositionStatus
from ..core.exceptions import (
    BrokerConnectionError, BrokerAuthError,
    OrderRejectedError, OrderPlacementError, MarketDataError,
)
from .base import BaseBroker, Quote, Instrument, MarginInfo

logger = logging.getLogger(__name__)


class ZerodhaBroker(BaseBroker):
    """
    Zerodha Kite Connect broker adapter.

    Requires:
    - ZERODHA_API_KEY    (env)
    - ZERODHA_API_SECRET (env)
    - ZERODHA_ACCESS_TOKEN (env / auto-generated via login flow)
    """

    name = "zerodha"

    def __init__(self) -> None:
        settings = get_settings()
        self._api_key = settings.broker.zerodha_api_key
        self._api_secret = settings.broker.zerodha_api_secret
        self._access_token = settings.broker.zerodha_access_token
        self._user_id = settings.broker.zerodha_user_id

        self._kite: Optional[KiteConnect] = None
        self._ticker: Optional[KiteTicker] = None
        self._connected: bool = False
        self._instrument_cache: dict[str, Instrument] = {}

    # ──────────────────────── Connection ──────────────────────────────
    async def connect(self) -> None:
        """Connect to Kite and optionally start the ticker."""
        try:
            if not self._api_key:
                raise BrokerAuthError("ZERODHA_API_KEY not set")

            self._kite = KiteConnect(api_key=self._api_key)

            if self._access_token:
                self._kite.set_access_token(self._access_token)
            else:
                raise BrokerAuthError(
                    "ZERODHA_ACCESS_TOKEN not set. "
                    "Run the auth flow or set it in .env"
                )

            # Verify connection
            profile = await asyncio.to_thread(self._kite.profile)
            self._user_id = profile.get("user_id", "")
            logger.info("Zerodha connected — user: %s", self._user_id)

            self._connected = True

            # Start ticker in background (for real-time quotes)
            self._ticker = KiteTicker(
                api_key=self._api_key,
                access_token=self._access_token,
            )
            # Ticker runs its own thread; we manage subscriptions separately

        except Exception as exc:
            raise BrokerConnectionError(f"Zerodha connection failed: {exc}") from exc

    async def disconnect(self) -> None:
        if self._ticker:
            await asyncio.to_thread(self._ticker.close)
            self._ticker = None
        self._kite = None
        self._connected = False
        logger.info("Zerodha disconnected")

    async def is_connected(self) -> bool:
        return self._connected and self._kite is not None

    # ──────────────────────── Market Data ─────────────────────────────
    async def get_quote(self, symbol: str, exchange: str) -> Quote:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            full_symbol = f"{exchange}:{symbol.upper()}"
            resp = await asyncio.to_thread(
                self._kite.quote, [full_symbol]
            )
            data = resp.get(full_symbol, {})
            return Quote(
                symbol=symbol.upper(),
                ltp=data.get("last_price", 0),
                open=data.get("ohlc", {}).get("open", 0),
                high=data.get("ohlc", {}).get("high", 0),
                low=data.get("ohlc", {}).get("low", 0),
                close=data.get("ohlc", {}).get("close", 0),
                volume=data.get("volume", 0),
                bid=data.get("depth", {}).get("buy", [{}])[0].get("price", 0) if data.get("depth", {}).get("buy") else 0,
                ask=data.get("depth", {}).get("sell", [{}])[0].get("price", 0) if data.get("depth", {}).get("sell") else 0,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        except Exception as exc:
            raise MarketDataError(f"Quote fetch failed for {symbol}: {exc}") from exc

    async def get_ltp(self, symbol: str, exchange: str) -> float:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            full_symbol = f"{exchange}:{symbol.upper()}"
            resp = await asyncio.to_thread(
                self._kite.ltp, [full_symbol]
            )
            return resp.get(full_symbol, {}).get("last_price", 0.0)
        except Exception as exc:
            raise MarketDataError(f"LTP fetch failed for {symbol}: {exc}") from exc

    async def get_instrument(self, symbol: str, exchange: str) -> Instrument:
        """Resolve instrument — uses cache, falls back to Kite instruments."""
        cache_key = f"{exchange}:{symbol.upper()}"
        if cache_key in self._instrument_cache:
            return self._instrument_cache[cache_key]

        if not self._kite:
            raise BrokerConnectionError("Not connected")

        try:
            instruments = await asyncio.to_thread(
                self._kite.instruments, exchange
            )
            for inst in instruments:
                if inst["tradingsymbol"] == symbol.upper():
                    item = Instrument(
                        symbol=inst["tradingsymbol"],
                        exchange=inst["exchange"],
                        token=inst["instrument_token"],
                        lot_size=inst.get("lot_size", 1),
                        expiry=inst.get("expiry", ""),
                        strike=inst.get("strike", 0),
                        instrument_type=inst.get("instrument_type", ""),
                    )
                    self._instrument_cache[cache_key] = item
                    return item

            # Fallback
            return Instrument(
                symbol=symbol.upper(), exchange=exchange, token=0, lot_size=1,
            )
        except Exception as exc:
            raise MarketDataError(f"Instrument lookup failed: {exc}") from exc

    # ──────────────────────── Orders ──────────────────────────────────
    async def place_order(self, order: Order) -> Order:
        if not self._kite:
            raise BrokerConnectionError("Not connected")

        try:
            kite_order_id = await asyncio.to_thread(
                self._kite.place_order,
                variety=self._kite.VARIETY_REGULAR,
                exchange=order.exchange or "NFO",
                tradingsymbol=order.symbol,
                transaction_type=order.direction,
                quantity=order.quantity,
                product=order.product,
                order_type=order.order_type,
                price=order.price,
                trigger_price=order.trigger_price,
            )

            order.broker_order_id = str(kite_order_id)
            order.status = OrderStatus.OPEN
            order.updated_at = datetime.now(timezone.utc)

            # Fetch fill status
            kite_order = await asyncio.to_thread(
                self._kite.order_history, kite_order_id
            )
            if kite_order:
                last = kite_order[-1]
                order.filled_quantity = last.get("filled_quantity", 0)
                order.average_price = last.get("average_price", 0)
                if last.get("status") == "COMPLETE":
                    order.status = OrderStatus.COMPLETE
                elif last.get("status") == "REJECTED":
                    order.status = OrderStatus.REJECTED
                    order.rejection_reason = last.get("status_message", "")

            return order

        except Exception as exc:
            raise OrderPlacementError(
                f"Zerodha order placement failed: {exc}"
            ) from exc

    async def modify_order(
        self, broker_order_id: str, new_price: float,
        new_trigger_price: Optional[float] = None,
    ) -> Order:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            kwargs = {
                "order_id": broker_order_id,
                "variety": self._kite.VARIETY_REGULAR,
                "price": new_price,
            }
            if new_trigger_price is not None:
                kwargs["trigger_price"] = new_trigger_price

            kite_order_id = await asyncio.to_thread(
                self._kite.modify_order, **kwargs
            )
            # Return updated order stub
            return await self.get_order_status(str(kite_order_id))
        except Exception as exc:
            raise OrderPlacementError(f"Order modify failed: {exc}") from exc

    async def cancel_order(self, broker_order_id: str) -> bool:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            await asyncio.to_thread(
                self._kite.cancel_order,
                order_id=broker_order_id,
                variety=self._kite.VARIETY_REGULAR,
            )
            return True
        except Exception:
            return False

    async def get_order_status(self, broker_order_id: str) -> Order:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            history = await asyncio.to_thread(
                self._kite.order_history, broker_order_id
            )
            if not history:
                return Order(
                    broker_order_id=broker_order_id,
                    symbol="", exchange="", direction="BUY", product="MIS",
                    quantity=0, status=OrderStatus.REJECTED, signal_id="",
                    rejection_reason="Not found",
                )
            last = history[-1]
            return Order(
                broker_order_id=broker_order_id,
                symbol=last.get("tradingsymbol", ""),
                exchange=last.get("exchange", ""),
                direction=last.get("transaction_type", "BUY"),
                product=last.get("product", "MIS"),
                quantity=last.get("quantity", 0),
                price=last.get("price", 0),
                trigger_price=last.get("trigger_price"),
                status=self._map_status(last.get("status", "")),
                filled_quantity=last.get("filled_quantity", 0),
                average_price=last.get("average_price", 0),
                rejection_reason=last.get("status_message", ""),
                signal_id="",
            )
        except Exception as exc:
            raise BrokerError(f"Order status fetch failed: {exc}") from exc

    # ──────────────────────── Positions ───────────────────────────────
    async def get_positions(self) -> list[Position]:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            resp = await asyncio.to_thread(self._kite.positions)
            positions: list[Position] = []
            for item in resp.get("net", []):
                qty = item.get("quantity", 0)
                if qty == 0:
                    continue
                pos = Position(
                    symbol=item.get("tradingsymbol", ""),
                    exchange=item.get("exchange", ""),
                    direction="BUY" if qty > 0 else "SELL",
                    product=item.get("product", "MIS"),
                    quantity=abs(qty),
                    entry_price=item.get("average_price", 0),
                    current_price=item.get("last_price", 0),
                    pnl=item.get("pnl", 0),
                )
                positions.append(pos)
            return positions
        except Exception as exc:
            raise MarketDataError(f"Position fetch failed: {exc}") from exc

    async def get_position(self, symbol: str) -> Optional[Position]:
        positions = await self.get_positions()
        for p in positions:
            if p.symbol.upper() == symbol.upper():
                return p
        return None

    # ──────────────────────── Account ─────────────────────────────────
    async def get_margins(self) -> MarginInfo:
        if not self._kite:
            raise BrokerConnectionError("Not connected")
        try:
            resp = await asyncio.to_thread(self._kite.margins)
            equity = resp.get("equity", {})
            return MarginInfo(
                symbol="TOTAL",
                total_margin=equity.get("net", 0),
                span_margin=equity.get("span", 0),
                exposure_margin=equity.get("exposure", 0),
            )
        except Exception as exc:
            raise MarketDataError(f"Margin fetch failed: {exc}") from exc

    async def get_account_balance(self) -> float:
        margins = await self.get_margins()
        return margins.total_margin

    # ──────────────────────── Helpers ─────────────────────────────────
    @staticmethod
    def _map_status(kite_status: str) -> OrderStatus:
        mapping = {
            "OPEN": OrderStatus.OPEN,
            "COMPLETE": OrderStatus.COMPLETE,
            "CANCELLED": OrderStatus.CANCELLED,
            "REJECTED": OrderStatus.REJECTED,
            "TRIGGER PENDING": OrderStatus.TRIGGER_PENDING,
        }
        return mapping.get(kite_status.upper(), OrderStatus.PENDING)

from ..core.exceptions import BrokerError  # noqa: E402 — late import for BrokerError
