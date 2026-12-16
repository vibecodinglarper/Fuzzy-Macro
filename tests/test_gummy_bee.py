import cv2
import numpy as np
import pytest

from modules.macro import gummy_bee


def _bgr(*hsv):
    return tuple(int(v) for v in cv2.cvtColor(np.uint8([[hsv]]), cv2.COLOR_HSV2BGR)[0, 0])


# As measured on the cube in game.
PURPLE, TEAL = _bgr(145, 110, 170), _bgr(80, 215, 250)


def _screen(x=None, y=400, size=110, shape=(1080, 1920)):
    image = np.full((*shape, 3), (160, 110, 60), np.uint8)
    cv2.rectangle(image, (40, 420), (70, 450), PURPLE, -1)  # an inventory icon
    cv2.rectangle(image, (1300, 600), (1340, 640), PURPLE, -1)  # a plain purple bee
    if x is not None:
        cv2.rectangle(image, (x - size // 2, y - size // 2), (x + size // 2, y + size // 2), PURPLE, -1)
        for left, top, right, bottom in ((-35, -35, -20, 5), (20, -35, 35, 5), (-25, 20, 25, 40)):  # eyes and mouth
            cv2.rectangle(image, (x + left, y + top), (x + right, y + bottom), TEAL, -1)
    return image


def test_the_cube_is_found_and_bees_are_not():
    x, y, width = gummy_bee.find_cube(_screen(1101))
    assert abs(x - 1101) < 12 and abs(y - 400) < 12 and 80 < width < 130
    assert gummy_bee.find_cube(_screen()) is None


class Player:
    """Stands `side` studs left of the cube and `close` studs too close; a jump only lands on it when lined up."""

    def __init__(self, side, reachable=True, close=0.0):
        self.close = close
        self.side, self.reachable, self.top, self.keys = side, reachable, False, []
        self.keyboard = self

    def look(self):
        return self.side, 0.61 if self.top else 0.365 + self.close / gummy_bee.STUDS_PER_HEIGHT

    def walk(self, key, seconds, _haste):
        self.keys.append(key)
        self.side += {"d": -1, "a": 1}.get(key, 0) * seconds * 28
        self.close += {"w": 1, "s": -1}.get(key, 0) * seconds * 28

    def keyDown(self, key, _pause):
        self.keys.append(key)
        if key == "space":
            self.top = self.reachable and abs(self.side) < 1.5 and abs(self.close) < 1.5

    def keyUp(self, _key, _pause):
        pass


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(gummy_bee, "time", type("T", (), {"sleep": staticmethod(lambda _s: None)}))
    monkeypatch.setattr(gummy_bee, "is_stopped", lambda: False)
    monkeypatch.setattr(gummy_bee, "_look", lambda player: player.look())


@pytest.mark.parametrize("side, close, keys", [(8.2, 5.8, "ds"), (-3.0, 0, "a"), (0.2, 4, "s"), (0, -3, "w"), (0.2, 0.5, "")])
def test_one_step_each_way_then_one_jump(side, close, keys):
    player = Player(side, close=close)
    assert gummy_bee.climb(player)
    assert player.keys == [*keys, "w", "space"]


def test_from_a_wing_one_step_sideways_is_enough():
    player = Player(-6.7)  # from a flight in game
    player.top = True
    assert gummy_bee.climb(player) and player.keys == ["a"]


def test_nothing_is_tried_from_the_ledge_below_the_pad():
    player = Player(0)
    player.look = lambda: (6.0, 0.217)  # from a flight in game that was too short
    assert not gummy_bee.climb(player) and player.keys == []


def test_a_flight_that_ends_on_the_cube_needs_nothing():
    player = Player(0.8)
    player.top = True
    assert gummy_bee.climb(player) and player.keys == []


def test_a_miss_is_not_patched_up():
    player = Player(2, reachable=False)
    assert not gummy_bee.climb(player)
    assert player.keys.count("space") == 1


@pytest.mark.parametrize("reachable", (True, False))
def test_the_route_only_uses_gumdrops_on_top(reachable):
    from pathlib import Path

    player, played = Player(3, reachable), []
    player.climbGummyBee = lambda: gummy_bee.climb(player)
    player.playRoute = lambda steps, movespeed: played.extend(steps)
    exec((Path(__file__).parents[1] / "paths" / "masks" / "gummy.py").read_text(encoding="utf-8"), {}, {"self": player})
    assert (("use", "gumdrops") in played) == reachable
    assert played.count(("down", "e")) == 1  # the cannon's; the shop is opened by its prompt
