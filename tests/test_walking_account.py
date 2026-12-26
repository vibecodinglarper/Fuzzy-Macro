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


@pytest.mark.parametrize("reads, honey, looks", [
    (["349,315"], 349315, 1),
    (["349,315 (+8/sec)"], 349315, 1),
    (["3495315", "349,315"], 349315, 2),  # seen in the game: the comma read as a 5
    (["3495315", "315", "349,315"], 349315, 3),  # half the number does not count while a whole one can be found
    (["1,2345678", "1,234,678"], 1234678, 2),
    (["950"] * 4, 950, 4),
    (["349315"] * 4, 349315, 4),  # a text reader that misses commas still counts
    ([""] * 4, 0, 4),
])
def test_a_comma_read_as_a_digit_is_not_part_of_the_honey(monkeypatch, reads, honey, looks):
    seen = []

    def read(cap):
        seen.append(cap.size)
        return [(None, (reads[len(seen) - 1], 1.0))]

    monkeypatch.setattr(reports, "mssScreenshot", lambda *_args: Image.new("RGB", (245, 36)))
    monkeypatch.setattr(reports.ocr, "ocrFunc", read)
    macro = SimpleNamespace(
        robloxWindow=SimpleNamespace(mx=0, my=0, mw=1920, yOffset=21),
        _readHoneyNumber=reports.ReportMixin._readHoneyNumber,
        _honeyWithoutOutline=reports.ReportMixin._honeyWithoutOutline,
    )
    assert reports.ReportMixin.getHoney(macro) == honey
    assert len(seen) == looks


def test_honey_split_over_two_boxes_is_read_from_left_to_right(monkeypatch):
    def box(left):
        return [(left, 0), (left + 40, 0), (left + 40, 20), (left, 20)]

    boxes = [(box(0), ("ney", 1)), (box(90), ("362 (+57/sec", 1)), (box(50), ("440,", 1))]
    monkeypatch.setattr(reports.ocr, "ocrFunc", lambda _cap: boxes)
    assert reports.ReportMixin._readHoneyNumber(None) == (440362, True)


def test_only_the_digits_are_left_without_their_outline():
    cap = Image.new("RGB", (4, 1), (110, 113, 114))  # the grey bar
    cap.putpixel((1, 0), (255, 226, 120))  # a digit
    cap.putpixel((2, 0), (10, 10, 10))  # its outline
    picture = reports.ReportMixin._honeyWithoutOutline(cap)
    assert [picture.getpixel((x, 0))[0] for x in range(4)] == [255, 10, 255, 255]
