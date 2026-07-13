"""
──────────────────────────────────────────────────────────────────────
Scalping Trading Bot — State Machine
──────────────────────────────────────────────────────────────────────
Thread-safe bot lifecycle state with observers.

States:
  STOPPED  →  ACTIVE   (start)
  ACTIVE   →  PAUSED   (pause)
  PAUSED   →  ACTIVE   (resume)
  ACTIVE   →  LIQUIDATING (stop — gracefully close all)
  PAUSED   →  LIQUIDATING (stop — gracefully close all)
  *        →  EMERGENCY    (emergency — market close everything)
  *        →  STOPPED      (after liquidation / emergency resolved)
──────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timezone
from enum import Enum
from typing import Callable, Optional

from .models import BotState
from .exceptions import InvalidStateTransitionError, BotNotActiveError


# ──────────────────────────── Transition Map ─────────────────────────
VALID_TRANSITIONS: dict[BotState, set[BotState]] = {
    BotState.STOPPED:      {BotState.ACTIVE},
    BotState.ACTIVE:       {BotState.PAUSED, BotState.LIQUIDATING, BotState.EMERGENCY},
    BotState.PAUSED:       {BotState.ACTIVE, BotState.LIQUIDATING, BotState.EMERGENCY},
    BotState.LIQUIDATING:  {BotState.STOPPED, BotState.EMERGENCY},
    BotState.EMERGENCY:    {BotState.STOPPED},
}


StateObserver = Callable[[BotState, BotState], None]


class StateMachine:
    """
    Thread-safe finite state machine for bot lifecycle.

    Observers are notified on every valid state transition.
    """

    def __init__(self) -> None:
        self._state: BotState = BotState.STOPPED
        self._lock = threading.RLock()
        self._observers: list[StateObserver] = []
        self._state_history: list[tuple[BotState, datetime]] = [
            (BotState.STOPPED, datetime.now(timezone.utc))
        ]

    # ──────────────────────── Properties ─────────────────────────────
    @property
    def state(self) -> BotState:
        with self._lock:
            return self._state

    @property
    def is_active(self) -> bool:
        return self.state == BotState.ACTIVE

    @property
    def is_trading(self) -> bool:
        """True if bot can open new positions."""
        return self.state == BotState.ACTIVE

    @property
    def is_managing(self) -> bool:
        """True if bot should manage existing positions."""
        return self.state in {BotState.ACTIVE, BotState.PAUSED, BotState.LIQUIDATING}

    @property
    def is_stopped(self) -> bool:
        return self.state == BotState.STOPPED

    @property
    def history(self) -> list[tuple[BotState, datetime]]:
        with self._lock:
            return list(self._state_history)

    # ──────────────────────── Observers ───────────────────────────────
    def subscribe(self, observer: StateObserver) -> None:
        """Register a callback invoked on every state transition."""
        self._observers.append(observer)

    def unsubscribe(self, observer: StateObserver) -> None:
        """Remove a previously registered observer."""
        try:
            self._observers.remove(observer)
        except ValueError:
            pass

    def _notify(self, old_state: BotState, new_state: BotState) -> None:
        for obs in self._observers:
            try:
                obs(old_state, new_state)
            except Exception:
                pass  # Observer errors must not crash the bot

    # ──────────────────────── Transitions ─────────────────────────────
    def transition(self, target: BotState) -> None:
        """Attempt a state transition; raises if invalid."""
        with self._lock:
            old = self._state
            valid = VALID_TRANSITIONS.get(old, set())

            if target not in valid:
                raise InvalidStateTransitionError(
                    f"Cannot transition {old.value} → {target.value}"
                )

            self._state = target
            self._state_history.append((target, datetime.now(timezone.utc)))
            self._notify(old, target)

    # ──────────────────────── Convenience ─────────────────────────────
    def start(self) -> None:
        self.transition(BotState.ACTIVE)

    def pause(self) -> None:
        if self._state != BotState.ACTIVE:
            raise InvalidStateTransitionError(
                f"Cannot pause from {self._state.value} — must be ACTIVE"
            )
        self.transition(BotState.PAUSED)

    def resume(self) -> None:
        if self._state != BotState.PAUSED:
            raise InvalidStateTransitionError(
                f"Cannot resume from {self._state.value} — must be PAUSED"
            )
        self.transition(BotState.ACTIVE)

    def stop(self) -> None:
        if self._state not in (BotState.ACTIVE, BotState.PAUSED):
            raise InvalidStateTransitionError(
                f"Cannot stop from {self._state.value} — must be ACTIVE or PAUSED"
            )
        self.transition(BotState.LIQUIDATING)

    def emergency(self) -> None:
        """Emergency stop — immediate, from any state."""
        with self._lock:
            old = self._state
            self._state = BotState.EMERGENCY
            self._state_history.append((BotState.EMERGENCY, datetime.now(timezone.utc)))
            self._notify(old, BotState.EMERGENCY)

    def set_stopped(self) -> None:
        """Mark as fully stopped (after liquidation complete)."""
        with self._lock:
            old = self._state
            self._state = BotState.STOPPED
            self._state_history.append((BotState.STOPPED, datetime.now(timezone.utc)))
            self._notify(old, BotState.STOPPED)

    # ──────────────────────── Guard ───────────────────────────────────
    def require_state(self, *allowed: BotState) -> None:
        """Raise BotNotActiveError if current state is not in *allowed."""
        if self.state not in allowed:
            raise BotNotActiveError(
                f"Expected state in {[s.value for s in allowed]}, "
                f"got {self.state.value}"
            )

    def __repr__(self) -> str:
        return f"<StateMachine state={self.state.value}>"
