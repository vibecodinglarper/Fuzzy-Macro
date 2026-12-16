import json
from pathlib import Path

import pytest

from modules.macro import masks as masks_module
from modules.macro.masks import MaskMixin
from modules.macro.screen import ScreenMixin
from modules.misc import mask_choice as mc
from modules.submacros import routeRecorder as rec
from modules.submacros import routeTools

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


# Text read from the real pages in game, OCR slips included, by `routeTools replay <mask> --save-page`.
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

    _findNearWord = ScreenMixin._findNearWord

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


def test_keys_typed_outside_roblox_are_not_recorded():
    recording = rec.Recording()
    recording.event("w", True, 1.0, in_roblox=False)
    recording.event("w", False, 1.1, in_roblox=False)
    assert recording.finish() == []
    recording.event("w", True, 2.0)
    recording.event("w", False, 3.0, in_roblox=False)  # let go after leaving the window
    assert recording.finish() == [("down", "w"), ("wait", 1.0), ("up", "w")]


def test_a_recording_replays_the_same_keys(monkeypatch):
    recording = rec.Recording()
    for key, down, now in (("x", True, 0.5), ("a", False, 0.6), ("w", True, 1.0), ("w", True, 1.1), ("space", True, 2.0), ("space", False, 2.1)):
        recording.event(key, down, now)
    steps = recording.finish()
    assert steps == [("down", "w"), ("wait", 1.0), ("down", "space"), ("wait", 0.1), ("up", "space"), ("up", "w")]

    sent = []

    class Keyboard:
        @staticmethod
        def keyDown(key, _pause):
            if not sent:
                clock[0] += 2  # the first press looks up the Roblox window
            sent.append(("down", key))

        keyUp = staticmethod(lambda key, _pause: sent.append(("up", key)))

        @staticmethod
        def holdUntil(end):
            sent.append(("wait", round(end - clock[0], 3)))
            clock[0] = end + 0.05  # every wait ends late
            return end

    clock = [100.0]
    monkeypatch.setattr(masks_module, "time", type("Time", (), {"perf_counter": staticmethod(lambda: clock[0])}))
    monkeypatch.setattr(masks_module, "is_stopped", lambda: False)
    player = Player()
    player.keyboard = Keyboard
    exec(rec.route_source(steps, 29.0), {}, {"self": player})
    # The second wait is cut by what the first ran over, so the keys stay on the recording's clock.
    assert sent == [("down", "w"), ("wait", 1.0), ("down", "space"), ("wait", 0.05), ("up", "space"), ("up", "w")]
    sent.clear()
    player.playRoute([("down", "w"), ("wait", 1)], 25)
    assert sent[-1] == ("up", "w") and "recorded at 25" in player.messages[-1]


def test_only_turns_before_the_cannon_are_hurried():
    tap = [("down", "."), ("wait", 0.1), ("up", "."), ("wait", 0.4)]
    launch = [("down", "e"), ("wait", 0.1), ("up", "e"), ("wait", 0.8), *tap]
    assert masks_module.splitLeadIn(tap * 3 + launch) == ([".", ".", "."], launch)
    for first in ([("down", "w"), ("wait", 1), ("up", "w")], [("use", "gumdrops")]):
        assert masks_module.splitLeadIn(first + tap + launch) == ([], first + tap + launch)
    assert masks_module.splitLeadIn(tap) == ([], tap)


def _press(recorder, *names):
    from types import SimpleNamespace

    result = None
    for name in names:
        key = SimpleNamespace(char=name)
        result = recorder.press(key)
        recorder.release(key)
    return result


@pytest.fixture
def recorder(monkeypatch):
    monkeypatch.setattr(rec, "beep", lambda *tones: None)
    takes = []
    made = rec.Recorder(lambda steps: takes.append([value for action, value in steps if action == "down"]), lambda: True)
    made.takes = takes
    return made


def test_every_take_between_two_f7_presses_is_kept(recorder):
    _press(recorder, "w", "f7", "a", "f7", "s", "f7", "e", "d", "f7")
    assert recorder.takes == [["a"], ["e", "d"]]  # not the keys before or between the takes


def test_closing_saves_the_running_take(recorder):
    assert _press(recorder, "f7", "e", "f9") is False
    assert recorder.takes == [["e"]]


def test_an_empty_take_is_reported_not_saved(recorder, capsys):
    recorder.in_roblox = lambda: False
    _press(recorder, "f7", "e", "f7")
    assert recorder.takes == [] and "1 pressed outside Roblox" in capsys.readouterr().out


def test_a_new_take_never_overwrites_an_old_one(tmp_path):
    for key in ("w", "a"):
        rec.save_take(tmp_path, "diamond", [("down", key), ("wait", 1.0), ("up", key)], 29.0)
    assert "'w'" in (tmp_path / "takes" / "diamond-1.py").read_text()
    assert "'a'" in (tmp_path / "takes" / "diamond-2.py").read_text()
    assert "'a'" in (tmp_path / "diamond.py").read_text()


def test_only_one_route_tool_drives_roblox():
    first = routeTools.take_lock(0)
    port = first.getsockname()[1]
    assert routeTools.take_lock(port) is None
    first.close()
    again = routeTools.take_lock(port)
    assert again is not None
    again.close()


def test_route_tool_arguments():
    args = routeTools.parse_args(["replay", "demon", "--take", "2"])
    assert (args.action, args.mask, args.take) == ("replay", "demon", 2)
    assert routeTools.parse_args(["cannon", "--hive", "1"]).mask is None
    assert routeTools.parse_args(["start", "demon", "--from-slot", "4"]).from_slot == 4
    for bad in (["start"], ["start", "diamond", "--from-slot", "4"], ["replay", "demon", "--from-slot", "4"], ["swap"], ["replay", "crown"], ["swap", "demon", "--take", "1"]):
        with pytest.raises(SystemExit):
            routeTools.parse_args(bad)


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


def test_a_saved_page_leaves_out_other_players():
    lines = [[[[0, 30]], ("424,052", 0.9)], [[[0, 900]], ("Equip", 0.9)], [[[0, 1043]], ("Someone has planted a Sprout", 0.9)]]
    assert routeTools.page_texts(lines, 1080) == ["Equip"]


def test_a_hotbar_slot_is_recorded_as_its_item():
    recording = rec.Recording({"6": "gumdrops"})
    for key, down, now in (("w", True, 1.0), ("w", False, 2.0), ("6", True, 2.5), ("6", True, 2.6), ("6", False, 2.7), ("3", True, 2.8), ("s", True, 4.5), ("s", False, 5.0)):
        recording.event(key, down, now)
    assert recording.finish() == [("down", "w"), ("wait", 1.0), ("up", "w"), ("wait", 0.5), ("use", "gumdrops"),
                                  ("wait", 2.0), ("down", "s"), ("wait", 0.5), ("up", "s")]
    assert recording.unknown_slots == {"3"}
    assert rec.parse_items(["6=Gumdrops"]) == {"6": "gumdrops"}
    assert rec.parse_items(["gumdrops"]) is None and rec.parse_items(["9=gumdrops"]) is None


def test_a_missing_item_ends_the_route_and_the_tries(clicks):
    player = Player()
    player.keyboard = type("Keys", (), {"keyDown": lambda *a: player.pressed.append(a[1]), "keyUp": lambda *a: None, "holdUntil": lambda _self, end: end})()
    player.inventory = []
    player.runPath = lambda _name: player.playRoute([("use", "gumdrops"), ("down", "s"), ("up", "s")])
    assert not player.ensureMask("pine tree", 10)
    assert player.trips == 1 and player.pressed == [] and "no gumdrops" in player.messages[-1]
