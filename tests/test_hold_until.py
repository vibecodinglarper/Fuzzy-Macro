"""holdUntil times recorded routes, so it must keep the keys down and end on the clock."""
import time

import pytest

from modules.controls import keyboard as kb


@pytest.fixture
def keys(monkeypatch):
    """A keyboard whose key presses are only noted, with "w" held."""
    sent = []
    state = {"stopped": False, "paused": False}
    monkeypatch.setattr(kb.keys, "keyUp", lambda key, **_kw: sent.append(("up", key)))
    monkeypatch.setattr(kb, "_sendDown", lambda key, *_a: sent.append(("down", key)))
    monkeypatch.setattr(kb, "_held", [kb._Hold("w")])
    monkeypatch.setattr(kb, "check_run_state", lambda: (state["stopped"], state["paused"]))
    monkeypatch.setattr(kb, "is_stopped", lambda: state["stopped"])
    monkeypatch.setattr(kb.virtual_display, "stalled", lambda: False)
    monkeypatch.setattr(kb.virtual_display, "input_allowed", lambda _kind: True)
    player = kb.keyboard(29, False, None)
    return player, sent, state


def test_the_keys_stay_down_and_the_deadline_stays_put(keys):
    player, sent, _ = keys
    end = time.perf_counter() + 0.15
    assert player.holdUntil(end) == end
    assert sent == []
    assert time.perf_counter() >= end


def test_a_pause_lets_go_and_moves_the_deadline(keys, monkeypatch):
    player, sent, state = keys
    state["paused"] = True

    def resume():
        time.sleep(0.1)
        state["paused"] = False
        return False

    monkeypatch.setattr(kb, "wait_while_paused", resume)
    end = time.perf_counter() + 0.05
    assert player.holdUntil(end) >= end + 0.1
    assert sent == [("up", "w"), ("down", "w")]


def test_stop_ends_it_at_once(keys):
    player, _, state = keys
    state["stopped"] = True
    begin = time.perf_counter()
    player.holdUntil(begin + 5)
    assert time.perf_counter() - begin < 1
