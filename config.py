"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Global Settings & Configuration
──────────────────────────────────────────────────────────────────────
Loads settings from environment variables and .env file with strict
Pydantic validation.
──────────────────────────────────────────────────────────────────────
"""

import os
from enum import Enum
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

# ──────────────────────────── Load .env ──────────────────────────────
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=False)


# ──────────────────────────── Enums ──────────────────────────────────
class Broker(str, Enum):
    ZERODHA = "zerodha"
    DHAN = "dhan"
    PAPER = "paper"


class TradingMode(str, Enum):
    LIVE = "live"
    PAPER = "paper"


class Exchange(str, Enum):
    NSE = "NSE"
    BSE = "BSE"
    NFO = "NFO"
    MCX = "MCX"
    CDS = "CDS"
    BFO = "BFO"


class Product(str, Enum):
    MIS = "MIS"        # Intraday
    NRML = "NRML"      # Carry-forward
    CNC = "CNC"        # Delivery


class PositionSizing(str, Enum):
    FIXED = "fixed"
    RISK_BASED = "risk_based"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SLM = "SL-M"


class Direction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


# ──────────────────────────── Settings ───────────────────────────────
class BrokerSettings(BaseSettings):
    """Broker-specific configuration."""
    broker: Broker = Broker.PAPER

    # Zerodha
    zerodha_api_key: str = ""
    zerodha_api_secret: str = ""
    zerodha_access_token: str = ""
    zerodha_user_id: str = ""

    # Dhan
    dhan_client_id: str = ""
    dhan_access_token: str = ""

    model_config = {"env_prefix": "", "extra": "ignore"}


class TradingSettings(BaseSettings):
    """Core trading configuration."""
    trading_mode: TradingMode = TradingMode.PAPER
    default_exchange: Exchange = Exchange.NFO
    default_product: Product = Product.MIS
    max_concurrent_positions: int = Field(default=3, ge=1, le=20)
    max_loss_per_trade: float = Field(default=2000.0, ge=0)
    max_daily_loss: float = Field(default=10000.0, ge=0)
    max_daily_profit: float = Field(default=25000.0, ge=0)
    trade_cooldown_seconds: int = Field(default=30, ge=0, le=300)

    model_config = {"env_prefix": "", "extra": "ignore"}


class StrategySettings(BaseSettings):
    """Scalping strategy parameters."""
    profit_targets: list[float] = Field(default_factory=lambda: [3.0, 4.0, 5.0])
    stop_loss_points: float = Field(default=3.0, gt=0)
    trailing_stop_loss: float = Field(default=0.0, ge=0)
    quantity_multiplier: int = Field(default=1, ge=1)
    max_holding_time_seconds: int = Field(default=300, ge=10, le=600)

    @field_validator("profit_targets", mode="before")
    @classmethod
    def _parse_targets(cls, v: object) -> list[float]:
        if isinstance(v, str):
            return [float(x.strip()) for x in v.split(",") if x.strip()]
        if isinstance(v, list):
            return [float(x) for x in v]
        return [3.0, 4.0, 5.0]

    model_config = {"env_prefix": "", "extra": "ignore"}


class RiskSettings(BaseSettings):
    """Risk management parameters."""
    risk_per_trade_pct: float = Field(default=1.0, ge=0.1, le=100.0)
    max_drawdown_pct: float = Field(default=10.0, ge=1.0, le=50.0)
    position_sizing_method: PositionSizing = PositionSizing.FIXED

    model_config = {"env_prefix": "", "extra": "ignore"}


class WebhookSettings(BaseSettings):
    """TradingView webhook configuration."""
    webhook_enabled: bool = False
    webhook_host: str = "0.0.0.0"
    webhook_port: int = Field(default=8080, ge=1024, le=65535)
    webhook_secret_token: str = ""

    model_config = {"env_prefix": "", "extra": "ignore"}


class LoggingSettings(BaseSettings):
    """Logging configuration."""
    log_level: str = "INFO"
    log_file: str = "logs/bot.log"

    model_config = {"env_prefix": "", "extra": "ignore"}


class TelegramSettings(BaseSettings):
    """Telegram alerting configuration."""
    telegram_enabled: bool = False
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    model_config = {"env_prefix": "", "extra": "ignore"}


# ──────────────────────────── Aggregate ──────────────────────────────
class Settings(BaseSettings):
    """Top-level settings aggregating all config sections."""

    broker: BrokerSettings = BrokerSettings()
    trading: TradingSettings = TradingSettings()
    strategy: StrategySettings = StrategySettings()
    risk: RiskSettings = RiskSettings()
    webhook: WebhookSettings = WebhookSettings()
    logging: LoggingSettings = LoggingSettings()
    telegram: TelegramSettings = TelegramSettings()

    @property
    def profit_targets(self) -> list[float]:
        return self.strategy.profit_targets  # type: ignore[return-value]

    model_config = {"env_prefix": "", "extra": "ignore"}


# ──────────────────────────── Singleton ──────────────────────────────
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Return the cached Settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Force-reload settings (useful after config changes)."""
    global _settings
    _settings = Settings()
    return _settings
