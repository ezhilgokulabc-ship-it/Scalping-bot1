"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Custom Exceptions
──────────────────────────────────────────────────────────────────────
"""


class TradingBotError(Exception):
    """Base exception for all bot errors."""
    pass


# ──────────────────────────── Broker ─────────────────────────────────
class BrokerError(TradingBotError):
    """Base for broker-related errors."""
    pass


class BrokerConnectionError(BrokerError):
    """Failed to connect or authenticate with the broker."""
    pass


class BrokerAuthError(BrokerError):
    """Authentication or token error."""
    pass


class OrderRejectedError(BrokerError):
    """Order was rejected by the broker."""
    def __init__(self, reason: str, order_id: str = ""):
        self.reason = reason
        self.order_id = order_id
        super().__init__(f"Order {order_id} rejected: {reason}")


class OrderPlacementError(BrokerError):
    """Failed to place order due to technical issue."""
    pass


class MarketDataError(BrokerError):
    """Failed to fetch market data."""
    pass


# ──────────────────────────── Risk ───────────────────────────────────
class RiskError(TradingBotError):
    """Base for risk-management violations."""
    pass


class MaxDrawdownExceeded(RiskError):
    """Maximum drawdown threshold breached."""
    pass


class MaxDailyLossExceeded(RiskError):
    """Maximum daily loss limit hit."""
    pass


class MaxDailyProfitExceeded(RiskError):
    """Maximum daily profit target reached."""
    pass


class PositionLimitExceeded(RiskError):
    """Maximum concurrent positions reached."""
    pass


class CooldownActiveError(RiskError):
    """Trade attempted during cooldown period."""
    pass


# ──────────────────────────── Strategy ───────────────────────────────
class StrategyError(TradingBotError):
    """Base for strategy errors."""
    pass


class InvalidSignalError(StrategyError):
    """Signal validation failed."""
    pass


# ──────────────────────────── State ──────────────────────────────────
class InvalidStateTransitionError(TradingBotError):
    """Attempted an illegal bot state transition."""
    pass


class BotNotActiveError(TradingBotError):
    """Operation requires bot to be ACTIVE."""
    pass
