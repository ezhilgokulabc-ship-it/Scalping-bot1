"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — TradingView Webhook Receiver
──────────────────────────────────────────────────────────────────────
FastAPI server that accepts TradingView alerts and converts them
into trading signals.

TradingView JSON payload example:
{
    "symbol": "NIFTY25APRFUT",
    "action": "BUY",
    "price": 22450.0,
    "strategy": "scalping",
    "exchange": "NFO",
    "secret": "your-webhook-secret"
}
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

import uvicorn
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..core.models import Signal, SignalSource
from ..core.state_machine import StateMachine

logger = logging.getLogger(__name__)

app = FastAPI(title="Scalping Bot — TradingView Webhook", version="1.0.0")

# These are set when the webhook server is started
_signal_queue: Optional[asyncio.Queue] = None
_state_machine: Optional[StateMachine] = None


def init_webhook(
    signal_queue: asyncio.Queue,
    state_machine: StateMachine,
) -> None:
    """Wire the webhook into the bot's signal queue."""
    global _signal_queue, _state_machine
    _signal_queue = signal_queue
    _state_machine = state_machine


# ──────────────────────────── Routes ─────────────────────────────────
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "ok",
        "bot_state": _state_machine.state.value if _state_machine else "unknown",
    }


@app.post("/webhook")
@app.post("/webhook/tradingview")
async def tradingview_webhook(request: Request):
    """
    Receive TradingView alert and enqueue as signal.

    Headers:
        Content-Type: application/json

    Body:
        {
            "symbol": "NIFTY25APRFUT",
            "action": "BUY",          // BUY or SELL
            "price": 22450.0,         // optional
            "strategy": "scalping",   // optional
            "exchange": "NFO",        // optional
            "secret": "..."           // must match WEBHOOK_SECRET_TOKEN
        }
    """
    if _signal_queue is None:
        raise HTTPException(status_code=503, detail="Bot not initialised")

    settings = get_settings()

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    # Verify secret if configured
    if settings.webhook.webhook_secret_token:
        secret = payload.get("secret", "")
        if secret != settings.webhook.webhook_secret_token:
            logger.warning("Webhook rejected — invalid secret")
            raise HTTPException(status_code=403, detail="Invalid secret")

    # Validate required fields
    symbol = payload.get("symbol", "").strip().upper()
    action = payload.get("action", "").strip().upper()

    if not symbol:
        raise HTTPException(status_code=400, detail="Missing 'symbol'")
    if action not in ("BUY", "SELL"):
        raise HTTPException(status_code=400, detail="action must be BUY or SELL")

    # Build signal
    signal = Signal(
        symbol=symbol,
        direction=action,
        source=SignalSource.TRADINGVIEW,
        exchange=payload.get("exchange", "NFO"),
        product=payload.get("product", "MIS"),
        price=payload.get("price"),
        quantity=payload.get("quantity"),
        strategy=payload.get("strategy", "scalping"),
        metadata=payload.get("metadata", {}),
    )

    # Enqueue
    await _signal_queue.put(signal)

    logger.info(
        "Webhook signal enqueued: %s %s @ %.2f",
        signal.symbol, signal.direction, signal.price or 0,
    )

    return JSONResponse(
        content={
            "status": "accepted",
            "signal_id": signal.id,
            "symbol": signal.symbol,
            "direction": signal.direction,
            "bot_state": _state_machine.state.value if _state_machine else "unknown",
        },
        status_code=202,
    )


@app.post("/webhook/command")
async def command_webhook(request: Request):
    """
    Receive manual commands via webhook.

    Body: {"command": "START" | "STOP" | "PAUSE" | "RESUME" | "EMERGENCY"}
    """
    if _state_machine is None:
        raise HTTPException(status_code=503, detail="Bot not initialised")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    command = payload.get("command", "").upper().strip()

    command_map = {
        "START": _state_machine.start,
        "STOP": _state_machine.stop,
        "PAUSE": _state_machine.pause,
        "RESUME": _state_machine.resume,
        "EMERGENCY": _state_machine.emergency,
    }

    action = command_map.get(command)
    if action is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown command: {command}. Valid: {list(command_map.keys())}",
        )

    try:
        action()
        return JSONResponse(
            content={"status": "ok", "command": command, "state": _state_machine.state.value}
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ──────────────────────────── Server ─────────────────────────────────
async def run_webhook_server() -> None:
    """Start the webhook server (non-blocking via uvicorn config)."""
    settings = get_settings()
    if not settings.webhook.webhook_enabled:
        logger.info("Webhook server disabled")
        return

    config = uvicorn.Config(
        app=app,
        host=settings.webhook.webhook_host,
        port=settings.webhook.webhook_port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    logger.info(
        "Webhook server listening on %s:%d",
        settings.webhook.webhook_host,
        settings.webhook.webhook_port,
    )
    await server.serve()
