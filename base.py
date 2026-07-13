"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Abstract Broker Interface
──────────────────────────────────────────────────────────────────────
Protocol that all broker adapters must implement.  This is the
single point of integration — add a new broker by subclassing
BaseBroker and registering it.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from ..core.models import Order, Position, Signal


# ──────────────────────────── Data Transfer ──────────────────────────
@dataclass
class Quote:
    """Real-time market quote."""
    symbol: str
    ltp: float           # Last traded price
    open: float = 0.0
    high: float = 0.0
    low: float = 0.0
    close: float = 0.0
    volume: int = 0
    bid: float = 0.0
    ask: float = 0.0
    timestamp: str = ""


@dataclass
class Instrument:
    """Instrument / contract master entry."""
    symbol: str
    exchange: str
    token: int
    lot_size: int
    expiry: str = ""
    strike: float = 0.0
    instrument_type: str = ""  # "FUT" | "CE" | "PE"


@dataclass
class MarginInfo:
    """Margin details for a symbol."""
    symbol: str
    total_margin: float
    span_margin: float
    exposure_margin: float


# ──────────────────────────── Abstract Broker ────────────────────────
class BaseBroker(ABC):
    """
    Abstract interface for broker integration.

    To add a new broker:
      1. Subclass BaseBroker
      2. Implement every abstract method
      3. Register in BrokerFactory
    """

    name: str = "base"

    # ──────────────────────── Connection ──────────────────────────────
    @abstractmethod
    async def connect(self) -> None:
        """Authenticate and establish connection."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Gracefully disconnect."""
        ...

    @abstractmethod
    async def is_connected(self) -> bool:
        """Check if connection is alive."""
        ...

    # ──────────────────────── Market Data ─────────────────────────────
    @abstractmethod
    async def get_quote(self, symbol: str, exchange: str) -> Quote:
        """Fetch latest quote for a symbol."""
        ...

    @abstractmethod
    async def get_ltp(self, symbol: str, exchange: str) -> float:
        """Convenience — return only the LTP."""
        ...

    @abstractmethod
    async def get_instrument(self, symbol: str, exchange: str) -> Instrument:
        """Resolve symbol to instrument details (lot size, token, etc.)."""
        ...

    # ──────────────────────── Orders ──────────────────────────────────
    @abstractmethod
    async def place_order(self, order: Order) -> Order:
        """
        Place an order.  Returns the order updated with broker_order_id
        and status.
        """
        ...

    @abstractmethod
    async def modify_order(
        self, broker_order_id: str, new_price: float,
        new_trigger_price: Optional[float] = None,
    ) -> Order:
        """Modify an existing order (price / trigger)."""
        ...

    @abstractmethod
    async def cancel_order(self, broker_order_id: str) -> bool:
        """Cancel an open order."""
        ...

    @abstractmethod
    async def get_order_status(self, broker_order_id: str) -> Order:
        """Get current status of an order from the broker."""
        ...

    # ──────────────────────── Positions ───────────────────────────────
    @abstractmethod
    async def get_positions(self) -> list[Position]:
        """Fetch all open positions from the broker."""
        ...

    @abstractmethod
    async def get_position(self, symbol: str) -> Optional[Position]:
        """Get position for a specific symbol."""
        ...

    # ──────────────────────── Account ─────────────────────────────────
    @abstractmethod
    async def get_margins(self) -> MarginInfo:
        """Fetch current margin utilisation."""
        ...

    @abstractmethod
    async def get_account_balance(self) -> float:
        """Available trading capital."""
        ...
