"""Fixes found while walking a small account through its quests: hand-ins, Presents and the walk home."""
from types import SimpleNamespace

import pytest

pytest.importorskip("PIL")
pytest.importorskip("pyautogui")

from PIL import Image

from modules.macro import navigation, quests
from modules.macro.navigation import NavigationMixin
from modules.macro.quests import QuestMixin
from modules.macro.route_memory import RouteMemory
from modules.macro.screen import ScreenMixin

WINDOW = SimpleNamespace(mx=0, my=0, mw=1920, mh=1080, multi=1)


class Player(NavigationMixin, QuestMixin, ScreenMixin):
    def __init__(self):
        self.robloxWindow = WINDOW


@pytest.mark.parametrize("text, complete", [
    ("defeat 20 rhino beetles. complete! talk to panda bear.", True),
    ("defeat 20 rhino beetles:comnletetalk todanderdoar", True),  # read on Windows, held up a hand-in
    ("defeat 20 rhino beetles. 12/20", False),
    ("collect 25,000 pollen from the sunflower field. 0/25,000", False),
])
def test_a_misread_letter_does_not_hide_a_finished_objective(text, complete):
    assert Player().saysComplete(text) is complete


def box(top):
    return [(20, top), (240, top), (240, top + 20), (20, top + 20)]


@pytest.mark.parametrize("rows, clicked", [
    ([("Black Bear", 5), ("Give Present to Black Bear.", 100), ("Talk to Black Bear.", 145)], True),
    ([("Black Bear", 5), ("Oh, hello there!", 100), ("Click to continue", 200)], False),
    ([("Black Bear", 5), ("Give Present to Black Bear.", 100)], False),  # never click without the other choice in sight
])
def test_a_present_is_never_given_away(monkeypatch, rows, clicked):
    moves, clicks = [], []
    monkeypatch.setattr(quests, "mssScreenshot", lambda *_args: None)
    monkeypatch.setattr(quests.ocr, "ocrRead", lambda _img: [(box(top), (text, 1.0)) for text, top in rows])
    monkeypatch.setattr(quests, "mouse", SimpleNamespace(
        getPos=lambda: (960, 880), moveTo=lambda x, y: moves.append((x, y)), click=lambda: clicks.append(moves[-1])))
    monkeypatch.setattr(quests.time, "sleep", lambda _seconds: None)
    assert Player().declinePresent() is clicked
    if clicked:
        top = int(1080 * 0.62)
        assert clicks == [(int(1920 * 0.36) + 130, top + 155)]
        assert moves[-1] == (960, 880)
    else:
        assert not clicks


def test_a_missed_hive_is_remembered_with_a_picture(monkeypatch, tmp_path):
    monkeypatch.setattr(navigation, "getUserDataPath", lambda name: str(tmp_path / name))
    monkeypatch.setattr(navigation, "mssScreenshot", lambda *_args: Image.new("RGBA", (40, 20)))
    player = Player()
    player.recordHiveWalk("clover", True)
    assert not (tmp_path / "missed_hive").exists()
    player.recordHiveWalk("dandelion", False)
    assert (tmp_path / "missed_hive" / "dandelion.jpg").exists()
    trips = RouteMemory(str(tmp_path / "route_memory.json")).load()
    assert trips["field_to_hive/clover"][0]["reached"] is True
    assert trips["field_to_hive/dandelion"][0]["reached"] is False
