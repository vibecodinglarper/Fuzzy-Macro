import pytest

from modules.macro import masks as masks_module
from modules.macro.masks import MaskMixin
from modules.misc import mask_choice as mc
from modules.submacros import routeRecorder as rec

ON = {"mask_auto_equip": True, "mask_blue_fields": "diamond", "mask_red_fields": "demon", "mask_white_fields": "leave"}


# What OCR read from the Diamond Mask's page in game on 2026-12-16 (its button said "Equipped"), slips included.
REAL_PAGE = ("E", "Leave Shop", "Cralting Cost", "Diamond Mask", "x250", "5B Honey", "Proudly show your extreme wealth to",
             "[Hat]", "xl.5 Blue Pollen", "+20% Bee Ability Rate", "#Passive: Bubble Bombs (Needs", "Bubble Mask)",
             "#Passive: Diamond Drain")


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
    (REAL_PAGE + ("Equipped",), mc.EQUIPPED),
    (REAL_PAGE + ("Equip",), mc.EQUIP),
    (REAL_PAGE + ("Purchase",), mc.NOT_OWNED),
    (REAL_PAGE + ("Craft",), mc.NOT_OWNED),
    (REAL_PAGE, mc.UNKNOWN),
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


class Player(MaskMixin):
    """A macro whose shop shows the given screens, one per read."""

    def __init__(self, *screens):
        self.setdat = {**ON, "movespeed": 29}
        self.screens, self.trips, self.messages, self.location = list(screens), 0, [], "spawn"
        self.logger = self.keyboard = self
        self.prompt, self.pressed = "eopen shop", []

    def webhook(self, _title, message, *args):
        self.messages.append(message)

    def getTextBesideE(self):
        return self.prompt

    def _compactPromptText(self, text):
        return "".join(ch for ch in text.lower() if ch.isalnum())

    def press(self, key):
        self.pressed.append(key)
        self.prompt = "eleave shop" if "open" in self.prompt else "eopen shop"

    def travelViaCannon(self, _name):
        self.trips += 1
        return True

    def runPath(self, _name):
        pass

    def reset(self, convert=True):
        self.location = "spawn"
        return True

    def _readMaskShop(self, _mask):
        return self.screens.pop(0) if self.screens else (mc.UNKNOWN, None)


@pytest.fixture
def clicks(monkeypatch):
    made = []

    class Time:
        time = staticmethod(lambda: 0.0)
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
        keyDown = staticmethod(lambda key, _pause: sent.append(("down", key)))
        keyUp = staticmethod(lambda key, _pause: sent.append(("up", key)))
        hold = staticmethod(lambda seconds: sent.append(("wait", seconds)))

    monkeypatch.setattr(masks_module, "is_stopped", lambda: False)
    player = Player()
    player.keyboard = Keyboard
    exec(rec.route_source(steps, 29.0), {}, {"self": player})
    assert sent == steps
    sent.clear()
    player.playRoute([("down", "w"), ("wait", 1)], 25)
    assert sent[-1] == ("up", "w") and "recorded at 25" in player.messages[-1]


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
