import json
from pathlib import Path

import pytest

from modules.macro import masks as masks_module
from modules.macro.masks import MaskMixin
from modules.macro.screen import ScreenMixin
from modules.misc import mask_choice as mc

ON = {"mask_auto_equip": True, "mask_blue_fields": "diamond", "mask_red_fields": "demon", "mask_white_fields": "leave"}


def _lines(*texts):
    return [[[[100, 50 * i], [200, 50 * i], [200, 50 * i + 30], [100, 50 * i + 30]], (text, 0.9)] for i, text in enumerate(texts)]


def test_the_field_color_decides_the_mask():
    assert mc.wanted_mask(ON, "pine_tree") == "diamond"
    assert mc.wanted_mask(ON, "rose") == "demon"
    assert mc.wanted_mask(ON, "sunflower") is None  # set to leave as is
    assert mc.wanted_mask(ON, "pine tree", 2) is None  # too short for a trip
    assert mc.wanted_mask({**ON, "mask_auto_equip": False}, "pine tree") is None


@pytest.mark.parametrize("texts, state", [
    (("Diamond Mask", "Bubble Bombs (Needs Bubble Mask)", "Equip"), mc.EQUIP),
    (("Diamond", "Mask", "Equip"), mc.EQUIP),
    (("Diamond Mask", "Equipped"), mc.EQUIPPED),
    (("Diamond Mask", "Purchase"), mc.NOT_OWNED),
    (("Diamond Mask", "Cost: 5,000,000,000 Honey", "Equip"), mc.NOT_OWNED),
    (("Diamond Mask", "Equip", "Buy"), mc.NOT_OWNED),
    (("Diamond Mask", "Equip", "Equip"), mc.UNKNOWN),
    (("Diamond Mask", "Equip this to gather more"), mc.UNKNOWN),
    (("Demon Mask", "Equip"), mc.UNKNOWN),
    (("Diamond Mask", "Demon Mask", "Equip"), mc.UNKNOWN),
    (("Equip",), mc.UNKNOWN),
    ((), mc.UNKNOWN),
])
def test_shop_screens(texts, state):
    found, box = mc.read_shop(_lines(*texts), "diamond")
    assert found == state
    assert (box is not None) == (state == mc.EQUIP)


PAGES = sorted((Path(__file__).parent / "mask_pages").glob("*.json"))


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.stem)
def test_real_pages(path):
    texts = json.loads(path.read_text(encoding="utf-8"))
    page = [text for text in texts if text not in ("Equip", "Equipped")]
    assert len(page) == len(texts) - 1, "the page must have been read with an Equip or Equipped button"
    for button, state in (("Equipped", mc.EQUIPPED), ("Equip", mc.EQUIP), ("Purchase", mc.NOT_OWNED), ("Craft", mc.NOT_OWNED)):
        assert mc.read_shop(_lines(*page, button), path.stem)[0] == state
    assert mc.read_shop(_lines(*page), path.stem)[0] == mc.UNKNOWN
    for other in mc.MASKS:
        if other != path.stem:
            assert mc.read_shop(_lines(*page, "Equip"), other)[0] == mc.UNKNOWN


class Player(MaskMixin):
    """A macro whose shop shows the given screens, one per read."""

    def __init__(self, *screens):
        self.setdat = {**ON, "movespeed": 29}
        self.screens, self.trips, self.messages, self.location = list(screens), 0, [], "spawn"
        self.logger = self.keyboard = self
        self.prompt, self.pressed = "eopen shop", []
        self.used, self.inventory = [], ["gumdrops"]
        self.walked, self.cannonFromHive, self.beside = [], True, True

    def webhook(self, _title, message, *args):
        self.messages.append(message)

    def getTextBesideE(self):
        return self.prompt

    def _compactPromptText(self, text):
        return "".join(ch for ch in text.lower() if ch.isalnum())

    _findNearWord = staticmethod(ScreenMixin._findNearWord)

    def press(self, key):
        self.pressed.append(key)
        self.prompt = "eleave shop" if "open" in self.prompt else "eopen shop"

    def travelViaCannon(self, _name):
        self.trips += 1
        return True

    def tileWalk(self, key, tiles):
        self.walked.append((key, tiles))

    def multiTileWalk(self, keys, tiles):
        self.walked.append((tuple(keys), tiles))

    def isBesideE(self, _words):
        return self.beside

    def runPath(self, _name):
        pass

    def useItemInInventory(self, item):
        self.used.append(item)
        return item in self.inventory

    def reset(self, convert=True):
        self.location = "spawn"
        return True

    def _readMaskShop(self, _mask):
        return self.screens.pop(0) if self.screens else (mc.UNKNOWN, None)


@pytest.fixture
def clicks(monkeypatch):
    made = []

    class Time:
        time = perf_counter = staticmethod(lambda: 0.0)
        sleep = staticmethod(lambda _seconds: None)

    monkeypatch.setattr(masks_module, "time", Time)
    monkeypatch.setattr(masks_module, "is_stopped", lambda: False)
    monkeypatch.setattr(masks_module.os.path, "isfile", lambda _path: True)
    monkeypatch.setattr(masks_module.mouse, "moveTo", lambda x, y: made.append((x, y)))
    monkeypatch.setattr(masks_module.mouse, "click", lambda: None)
    return made


def test_the_wrong_mask_is_swapped_once(clicks):
    player = Player((mc.EQUIP, (500, 600)), (mc.EQUIP, (500, 600)), (mc.UNKNOWN, None), (mc.EQUIPPED, None))
    assert player.ensureMask("pine tree", 10)
    assert clicks == [(500, 600)] and player.location == "spawn"
    assert player.ensureMask("bamboo", 10)
    assert player.trips == 1  # known now, no second trip


def test_a_mask_already_on_is_not_clicked(clicks):
    assert Player((mc.EQUIPPED, None)).ensureMask("pine tree", 10)
    assert clicks == []


def test_the_shop_is_opened_and_left(clicks):
    player = Player((mc.EQUIPPED, None))
    assert player.ensureMask("pine tree", 10) and player.pressed == ["e", "e"]


def test_a_misread_prompt_still_opens_the_shop(clicks):
    player = Player((mc.EQUIPPED, None))
    reads = ["adsnoiiodd", "eopen snop"]
    player.getTextBesideE = lambda: reads.pop(0) if reads else player.prompt
    assert player.ensureMask("pine tree", 10) and player.pressed == ["e", "e"]


def test_a_shop_the_route_opened_is_not_closed_before_reading(clicks):
    player = Player((mc.EQUIPPED, None))
    player.prompt = "eleave shop"
    player._openMaskShop()
    assert player.pressed == []


def test_e_is_not_pressed_at_another_prompt(clicks):
    player = Player((mc.UNKNOWN, None), (mc.UNKNOWN, None))
    player.prompt = "euse the wealth clock"
    assert not player.ensureMask("pine tree", 10) and player.pressed == []


def test_an_unowned_mask_is_never_clicked_and_not_retried(clicks):
    player = Player((mc.NOT_OWNED, None))
    assert not player.ensureMask("pine tree", 10)
    assert not player.ensureMask("pine tree", 10)
    assert clicks == [] and player.trips == 1


def test_a_button_that_changes_between_reads_is_not_clicked(clicks):
    player = Player((mc.EQUIP, (500, 600)), (mc.NOT_OWNED, None))
    assert not player.ensureMask("pine tree", 10)
    assert clicks == []


def test_an_unreachable_shop_is_given_up(clicks):
    player = Player()
    assert not player.ensureMask("pine tree", 10)
    assert player.trips == masks_module.ATTEMPTS
    assert not player.ensureMask("pine tree", 10)
    assert player.trips == masks_module.ATTEMPTS


def test_no_route_means_no_trip(clicks, monkeypatch):
    monkeypatch.setattr(masks_module.os.path, "isfile", lambda _path: False)
    player = Player()
    assert not player.ensureMask("pine tree", 10)
    assert not player.ensureMask("pine tree", 10)
    assert player.trips == 0 and len(player.messages) == 1


def test_only_turns_before_the_cannon_are_hurried():
    tap = [("down", "."), ("wait", 0.1), ("up", "."), ("wait", 0.4)]
    launch = [("down", "e"), ("wait", 0.1), ("up", "e"), ("wait", 0.8), *tap]
    assert masks_module.splitLeadIn(tap * 3 + launch) == ([".", ".", "."], launch)
    for first in ([("down", "w"), ("wait", 1), ("up", "w")], [("use", "gumdrops")]):
        assert masks_module.splitLeadIn(first + tap + launch) == ([], first + tap + launch)
    assert masks_module.splitLeadIn(tap) == ([], tap)


@pytest.mark.parametrize("slot", range(1, 7))
def test_a_hive_start_differs_by_slot_only_before_the_first_corner(clicks, slot):
    player = Player((mc.EQUIPPED, None))
    player.setdat["hive_number"], player.location = slot, "collect"
    assert player.ensureMask("rose", 10)
    assert player.trips == 0  # never the cannon
    # From the last slot going left right away would pass in front of the first corner.
    # In the open as far as the last hive; along the hives the player can get stuck between two.
    across = [("a", pytest.approx(9.2 * (6 - slot)))] if slot < 6 else []
    assert player.walked[:len(across) + 2] == [*across, ("w", 5), ("a", 4)]
    other = Player()
    other.setdat["hive_number"] = 1
    other.travelToMaskRoute("demon")
    rest = player.walked[len(across) + 2:]
    assert rest == other.walked[-len(rest):] and rest[0][0] == ("w", "a")


def test_a_hive_start_without_the_hive_counts_from_slot_three(clicks):
    player = Player()
    player.setdat["hive_number"], player.cannonFromHive = 1, False
    assert player.travelToMaskRoute("demon")
    assert player.walked[0] == ("a", pytest.approx(9.2 * 3))


def test_a_route_is_not_started_away_from_the_honey_dispenser(clicks):
    player = Player()
    player.setdat["hive_number"], player.beside = 1, False
    player.runPath = lambda _name: pytest.fail("the route ran from the wrong place")
    assert not player.ensureMask("rose", 10)
    assert "demon" in player.skippedMasks and clicks == []


def test_a_missing_item_ends_the_route_and_the_tries(clicks):
    player = Player()
    player.keyboard = type("Keys", (), {"keyDown": lambda *a: player.pressed.append(a[1]), "keyUp": lambda *a: None, "holdUntil": lambda _self, end: end})()
    player.inventory = []
    player.runPath = lambda _name: player.playRoute([("use", "gumdrops"), ("down", "s"), ("up", "s")])
    assert not player.ensureMask("pine tree", 10)
    assert player.trips == 1 and player.pressed == [] and "no gumdrops" in player.messages[-1]


def test_an_account_without_the_red_cannon_makes_no_trip(clicks):
    player = Player((mc.EQUIPPED, None))
    player.setdat["walk_to_fields"] = True
    assert not player.ensureMask("pine tree", 10) and player.trips == 0
