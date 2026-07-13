"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Core Data Models
──────────────────────────────────────────────────────────────────────
Immutable domain objects for orders, trades, positions, signals.
Pydantic models ensure strict validation throughout the pipeline.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# ──────────────────────────── Enums ──────────────────────────────────
class OrderStatus(str, Enum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    COMPLETE = "COMPLETE"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    TRIGGER_PENDING = "TRIGGER_PENDING"


class PositionStatus(str, Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    PARTIALLY_CLOSED = "PARTIALLY_CLOSED"


class BotState(str, Enum):
    """Top-level bot lifecycle states."""
    STOPPED = "STOPPED"                # Bot not running
    ACTIVE = "ACTIVE"                  # Actively scanning & trading
    PAUSED = "PAUSED"                  # No new entries, managing open
    LIQUIDATING = "LIQUIDATING"        # Exiting all positions
    EMERGENCY = "EMERGENCY"            # Emergency stop — close all immediately


class SignalSource(str, Enum):
    TRADINGVIEW = "TRADINGVIEW"
    CLI = "CLI"
    INTERNAL = "INTERNAL"


# ──────────────────────────── Core Models ────────────────────────────
class Signal(BaseModel):
    """A trading signal — the instruction to buy or sell."""
    id: str = Field(default_factory=lambda: f"sig-{uuid.uuid4().hex[:8]}")
    symbol: str = Field(..., min_length=1, description="Trading symbol, e.g. NIFTY25APRFUT")
    direction: str = Field(..., pattern="^(BUY|SELL)$")
    source: SignalSource = SignalSource.TRADINGVIEW
    exchange: str = Field(default="NFO")
    product: str = Field(default="MIS")
    price: Optional[float] = None
    quantity: Optional[int] = None
    strategy: str = Field(default="scalping")
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict = Field(default_factory=dict)

    @field_validator("symbol")
    @classmethod
    def _upper_symbol(cls, v: str) -> str:
        return v.upper().strip()


class Order(BaseModel):
    """Represents a single order sent to the broker."""
    id: str = Field(default_factory=lambda: f"ord-{uuid.uuid4().hex[:8]}")
    signal_id: str
    broker_order_id: Optional[str] = None
    symbol: str
    exchange: str
    direction: str
    product: str
    order_type: str = "MARKET"
    quantity: int = Field(..., gt=0)
    price: Optional[float] = None
    trigger_price: Optional[float] = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: int = 0
    average_price: float = 0.0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    rejection_reason: Optional[str] = None

    @property
    def is_filled(self) -> bool:
        return self.status == OrderStatus.COMPLETE and self.filled_quantity > 0


class Position(BaseModel):
    """A live or closed position."""
    id: str = Field(default_factory=lambda: f"pos-{uuid.uuid4().hex[:8]}")
    symbol: str
    exchange: str
    direction: str
    product: str
    quantity: int = Field(..., gt=0)
    entry_price: float = Field(..., gt=0)
    current_price: float = 0.0
    exit_price: Optional[float] = None
    status: PositionStatus = PositionStatus.OPEN
    stop_loss: float = 0.0
    targets: list[float] = Field(default_factory=list)
    trailing_sl: float = 0.0
    entry_order_id: str = ""
    exit_order_id: str = ""
    opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: Optional[datetime] = None
    pnl: float = 0.0
    pnl_points: float = 0.0

    @property
    def is_open(self) -> bool:
        return self.status == PositionStatus.OPEN

    @property
    def holding_seconds(self) -> float:
        return (datetime.now(timezone.utc) - self.opened_at).total_seconds()


class Trade(BaseModel):
    """A completed round-trip trade (entry + exit)."""
    id: str = Field(default_factory=lambda: f"trd-{uuid.uuid4().hex[:8]}")
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    quantity: int
    pnl: float
    pnl_points: float
    entry_time: datetime
    exit_time: datetime
    exit_reason: str  # "target", "stop_loss", "manual", "timeout", "emergency"
    strategy: str = "scalping"


class DailyStats(BaseModel):
    """Running statistics for the current trading day."""
    date: str = Field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    gross_pnl: float = 0.0
    net_pnl: float = 0.0
    cumulative_pnl: float = 0.0
    current_drawdown: float = 0.0
    max_drawdown: float = 0.0
    peak_pnl: float = 0.0
    win_rate: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    avg_holding_seconds: float = 0.0
