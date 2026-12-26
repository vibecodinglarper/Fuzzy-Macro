"""Fixes found while walking a small account through its quests: hand-ins and the walk home."""
from types import SimpleNamespace

import pytest

pytest.importorskip("PIL")
pytest.importorskip("pyautogui")

from PIL import Image

from modules.macro import navigation, reports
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


@pytest.mark.parametrize("text, honey", [
    ("156,567", 156567),
    ("156.567", 156567),
    ("156.5678/sec)", 0),  # the rate lost its "(+": read as 1,565,678 before
    ("156,567 (+8/sec)", 156567),
])
def test_the_honey_rate_is_not_part_of_the_honey(monkeypatch, text, honey):
    monkeypatch.setattr(reports.ocr, "ocrFunc", lambda _cap: [(None, (text, 1.0))])
    assert reports.ReportMixin._readHoneyNumber(None) == honey
