"""Cannon misses fall back to walking; the hive search stops once it is off the hive row."""
import os
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"

# the macro package reads its data files relative to src/ when it is imported
_cwd = os.getcwd()
os.chdir(SRC)
try:
    from modules.macro import hive as hive_module
    from modules.macro.hive import HiveMixin
    from modules.macro.navigation import NavigationMixin
finally:
    os.chdir(_cwd)


class Log:
    def __init__(self):
        self.messages = []

    def webhook(self, title, message, *args, **kwargs):
        self.messages.append(message)


@pytest.fixture
def nav(monkeypatch):
    monkeypatch.chdir(SRC)  # routes are found relative to src/, as when the macro runs
    n = NavigationMixin()
    n.setdat = {"walk_to_fields": False}
    n.logger = Log()
    return n


def test_cannon_miss_walks_for_the_rest_of_the_session(nav):
    assert not nav.walksToField("pine tree")
    assert nav.cannonMissed("pine tree", walked=False)
    assert nav.walksToField("pine tree")
    assert nav.walksToField("pine_tree")
    assert not nav.walksToField("sunflower")  # only the field that missed
    assert "walking there" in nav.logger.messages[-1]


def test_a_missed_walk_gives_the_cannon_back(nav):
    nav.cannonMissed("pine tree", walked=False)
    assert not nav.cannonMissed("pine tree", walked=True)
    assert not nav.walksToField("pine tree")


def test_no_fallback_without_a_walking_route(nav):
    assert not nav.cannonMissed("no such field", walked=False)
    assert not nav.walksToField("no such field")


def test_walk_to_fields_and_mushroom_still_walk(nav):
    assert nav.walksToField("mushroom")
    nav.setdat["walk_to_fields"] = True
    assert nav.walksToField("sunflower")


class FakeClock:
    """Each look at the clock moves it on a second, so the 10 s pad deadline passes quickly."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        self.now += 1.0
        return self.now

    def sleep(self, _seconds):
        pass


class Keys:
    def __init__(self):
        self.downs = 0

    def keyDown(self, *_args):
        self.downs += 1

    def keyUp(self, *_args):
        pass


def hive_searcher(occupied_after=None):
    h = HiveMixin.__new__(HiveMixin)
    h.keyboard = Keys()
    h.logger = Log()
    h._hiveAcquisitionControlStatus = lambda: "running"
    h.anyHivePromptVisible = lambda walking=False: False
    h.claimHivePromptVisible = lambda walking=False: False
    h.occupiedHivePromptVisible = lambda walking=False: occupied_after is not None and h.keyboard.downs >= occupied_after
    return h


def test_hive_search_stops_after_two_pads_without_prompts(monkeypatch):
    monkeypatch.setattr(hive_module, "time", FakeClock())
    h = hive_searcher()
    h._hiveRowMisses = 0
    assert h.moveToNextHiveSlot(2, "a") == 0
    assert h.moveToNextHiveSlot(3, "a") == 0
    walked = h.keyboard.downs
    assert h.moveToNextHiveSlot(4, "a") == 0
    assert h.keyboard.downs == walked  # gave up without walking
    assert any("off the hive row" in m for m in h.logger.messages)


def test_an_occupied_prompt_resets_the_count(monkeypatch):
    monkeypatch.setattr(hive_module, "time", FakeClock())
    h = hive_searcher(occupied_after=1)
    h._hiveRowMisses = 1
    h.moveToNextHiveSlot(2, "a")
    assert h._hiveRowMisses == 0
