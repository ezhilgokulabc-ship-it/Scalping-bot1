"""
Tests for the State Machine.
"""

import pytest

from src.core.state_machine import StateMachine
from src.core.models import BotState
from src.core.exceptions import InvalidStateTransitionError


class TestStateMachine:
    """State machine lifecycle tests."""

    def test_initial_state_is_stopped(self):
        sm = StateMachine()
        assert sm.state == BotState.STOPPED
        assert sm.is_stopped

    def test_start_transition(self):
        sm = StateMachine()
        sm.start()
        assert sm.state == BotState.ACTIVE
        assert sm.is_active
        assert sm.is_trading

    def test_pause_resume(self):
        sm = StateMachine()
        sm.start()
        sm.pause()
        assert sm.state == BotState.PAUSED
        assert not sm.is_trading
        assert sm.is_managing

        sm.resume()
        assert sm.state == BotState.ACTIVE
        assert sm.is_trading

    def test_stop_from_active(self):
        sm = StateMachine()
        sm.start()
        sm.stop()
        assert sm.state == BotState.LIQUIDATING
        assert not sm.is_trading
        assert sm.is_managing

    def test_stop_from_paused(self):
        sm = StateMachine()
        sm.start()
        sm.pause()
        sm.stop()
        assert sm.state == BotState.LIQUIDATING

    def test_emergency_from_any_state(self):
        for start_state in BotState:
            sm = StateMachine()
            # Manually set state
            sm._state = start_state
            sm.emergency()
            assert sm.state == BotState.EMERGENCY

    def test_stopped_after_emergency(self):
        sm = StateMachine()
        sm.start()
        sm.emergency()
        assert sm.state == BotState.EMERGENCY
        sm.set_stopped()
        assert sm.state == BotState.STOPPED

    def test_invalid_transition_raises(self):
        sm = StateMachine()
        with pytest.raises(InvalidStateTransitionError):
            sm.pause()  # Cannot pause from STOPPED

        with pytest.raises(InvalidStateTransitionError):
            sm.resume()  # Cannot resume from STOPPED

    def test_require_state(self):
        sm = StateMachine()
        sm.require_state(BotState.STOPPED)  # OK

        with pytest.raises(Exception):
            sm.require_state(BotState.ACTIVE)

    def test_observer_notified(self):
        sm = StateMachine()
        transitions = []

        def observer(old, new):
            transitions.append((old, new))

        sm.subscribe(observer)
        sm.start()
        assert len(transitions) == 1
        assert transitions[0] == (BotState.STOPPED, BotState.ACTIVE)

    def test_unsubscribe(self):
        sm = StateMachine()
        calls = []

        def obs(old, new):
            calls.append(new)

        sm.subscribe(obs)
        sm.unsubscribe(obs)
        sm.start()
        assert len(calls) == 0

    def test_history(self):
        sm = StateMachine()
        sm.start()
        sm.pause()
        history = sm.history
        assert len(history) == 3  # STOPPED, ACTIVE, PAUSED
        assert history[0][0] == BotState.STOPPED
        assert history[1][0] == BotState.ACTIVE
        assert history[2][0] == BotState.PAUSED
