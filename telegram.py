"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — Telegram Alerts
──────────────────────────────────────────────────────────────────────
Sends trade alerts and status updates via Telegram Bot API.
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from ..config import get_settings

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


class TelegramNotifier:
    """Sends formatted alerts to a Telegram chat."""

    def __init__(self) -> None:
        settings = get_settings()
        self._enabled = settings.telegram.telegram_enabled
        self._token = settings.telegram.telegram_bot_token
        self._chat_id = settings.telegram.telegram_chat_id
        self._client: Optional[httpx.AsyncClient] = None

    async def _ensure_client(self) -> None:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=10.0)

    @property
    def is_enabled(self) -> bool:
        return self._enabled and bool(self._token) and bool(self._chat_id)

    async def send(self, message: str, parse_mode: str = "HTML") -> bool:
        """Send a message. Returns True on success."""
        if not self.is_enabled:
            return False

        await self._ensure_client()
        try:
            url = f"{TELEGRAM_API}/bot{self._token}/sendMessage"
            resp = await self._client.post(url, json={
                "chat_id": self._chat_id,
                "text": message,
                "parse_mode": parse_mode,
                "disable_web_page_preview": True,
            })
            if resp.status_code != 200:
                logger.warning("Telegram send failed: %s", resp.text)
                return False
            return True
        except Exception as exc:
            logger.warning("Telegram error: %s", exc)
            return False

    async def send_entry(
        self, symbol: str, direction: str, price: float,
        quantity: int, sl: float, targets: list[float],
    ) -> None:
        """Format and send entry alert."""
        targets_str = " / ".join(f"T{i+1}: {t:.2f}" for i, t in enumerate(targets))
        msg = (
            f"🟢 <b>ENTRY</b> — {symbol}\n"
            f"<code>{direction} @ {price:.2f}</code>\n"
            f"Qty: {quantity} | SL: {sl:.2f}\n"
            f"Targets: {targets_str}"
        )
        await self.send(msg)

    async def send_exit(
        self, symbol: str, direction: str, entry: float,
        exit_price: float, pnl: float, pnl_pts: float, reason: str,
    ) -> None:
        """Format and send exit alert."""
        emoji = "🟢" if pnl > 0 else "🔴"
        sign = "+" if pnl > 0 else ""
        msg = (
            f"{emoji} <b>EXIT</b> — {symbol} ({reason})\n"
            f"<code>{direction} | Entry: {entry:.2f} → Exit: {exit_price:.2f}</code>\n"
            f"PnL: {sign}₹{pnl:,.2f} ({sign}{pnl_pts:+.1f} pts)"
        )
        await self.send(msg)

    async def send_alert(self, title: str, body: str) -> None:
        """Generic alert."""
        msg = f"⚠️ <b>{title}</b>\n{body}"
        await self.send(msg)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
