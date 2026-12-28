"""Shift only toggles Shift Lock, so the macro looks at what the game does with the cursor before pressing it."""
from types import SimpleNamespace

import pytest

from modules.macro import shift_lock
from modules.macro.shift_lock import ShiftLockMixin


class Player(ShiftLockMixin):
    def __init__(self, gathering=False):
        self.presses, self.isGathering, self._gatherShiftLockEnabled = [], gathering, True
        self.keyboard = SimpleNamespace(press=lambda key, cleanup=False: self.presses.append(key))
        self.robloxWindow = SimpleNamespace(mx=0, my=0, mw=1920, mh=1080)
        self.logger = SimpleNamespace(webhook=lambda *_args: None)


@pytest.fixture
def game(monkeypatch):
    def pinned(state):
        monkeypatch.setattr(shift_lock, "mouse", SimpleNamespace(pinned=lambda: state, moveTo=lambda *_args: None))
        monkeypatch.setattr(shift_lock, "time", SimpleNamespace(sleep=lambda _seconds: None))
    return pinned


@pytest.mark.parametrize("state, presses", [(True, 0), (False, 1), (None, 1)])
def test_turning_it_on(game, state, presses):
    game(state)
    player = Player()
    player.enableShiftLock()
    assert len(player.presses) == presses


@pytest.mark.parametrize("state, presses", [(True, 1), (False, 0), (None, 1)])
def test_turning_it_off(game, state, presses):
    game(state)
    player = Player()
    player.disableShiftLock()
    assert len(player.presses) == presses


@pytest.mark.parametrize("state, gathering, released", [
    (True, False, True),   # left on by a stop in the middle of a gather
    (True, True, False),   # the gather wants it
    (False, False, False),
    (None, False, False),  # can't be told, so nothing is pressed blindly
])
def test_a_leftover_lock_is_released(game, state, gathering, released):
    game(state)
    player = Player(gathering)
    assert player.releaseLeftoverShiftLock() is released
    assert player.presses == (["shift"] if released else [])
    assert player._gatherShiftLockEnabled is (not released)
