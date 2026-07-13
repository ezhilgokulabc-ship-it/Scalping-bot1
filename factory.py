"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Broker Factory
──────────────────────────────────────────────────────────────────────
Registry of broker implementations with namespaced instantiation.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

from typing import Type

from ..core.exceptions import BrokerError
from .base import BaseBroker
from .paper import PaperBroker
from .zerodha import ZerodhaBroker
from .dhan import DhanBroker


# ──────────────────────────── Registry ───────────────────────────────
_broker_registry: dict[str, Type[BaseBroker]] = {
    "paper":   PaperBroker,
    "zerodha": ZerodhaBroker,
    "dhan":    DhanBroker,
}


def register_broker(name: str, cls: Type[BaseBroker]) -> None:
    """Register a custom broker implementation."""
    _broker_registry[name.lower()] = cls


def create_broker(name: str) -> BaseBroker:
    """
    Instantiate a broker by name.

    Args:
        name: "paper" | "zerodha" | "dhan"

    Returns:
        A configured broker instance.

    Raises:
        BrokerError: Unknown broker name.
    """
    cls = _broker_registry.get(name.lower())
    if cls is None:
        raise BrokerError(
            f"Unknown broker '{name}'. "
            f"Available: {list(_broker_registry.keys())}"
        )
    return cls()
