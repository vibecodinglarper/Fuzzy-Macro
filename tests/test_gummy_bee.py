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
    """Stands `side` studs left of the cube and `far` studs too far back; a jump only lands on it when lined up."""

    def __init__(self, side, reachable=True, far=0.0):
        self.far, self.falling = far, 0
        self.side, self.reachable, self.top, self.jumps = side, reachable, False, 0
        self.keyboard = self

    def walk(self, key, seconds, _haste):
        self.side += {"d": -1, "a": 1}.get(key, 0) * seconds * 28
        self.far += {"w": -1, "s": 1}.get(key, 0) * seconds * 28

    def look(self):
        if self.falling:
            self.falling -= 1
            return None
        return self.side, 0.61 if self.top else 0.365 + self.far / 60

    def keyDown(self, key, _pause):
        if key == "space":
            self.jumps += 1
            self.top = self.reachable and abs(self.side) < 1 and abs(self.far) < 1

    def keyUp(self, _key, _pause):
        pass


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(gummy_bee, "time", type("T", (), {"sleep": staticmethod(lambda _s: None)}))
    monkeypatch.setattr(gummy_bee, "is_stopped", lambda: False)
    monkeypatch.setattr(gummy_bee, "_look", lambda player: player.look())


def test_lines_up_before_jumping():
    for side in (4.5, -6.0, 0.2):
        for far in (0, 2.1, -4):  # 2.1 is the 0.40 that the jump fell short from in game
            player = Player(side, far=far)
            assert gummy_bee.climb(player) and player.jumps == 1


def test_already_on_top_does_nothing():
    player = Player(0.6)
    player.top = True
    assert gummy_bee.climb(player) and player.jumps == 0


def test_gives_up_instead_of_using_gumdrops_elsewhere():
    player = Player(2, reachable=False)
    assert not gummy_bee.climb(player)
    assert player.jumps == gummy_bee.TRIES


@pytest.mark.parametrize("reachable", (True, False))
def test_the_route_only_uses_gumdrops_on_top(reachable):
    from pathlib import Path

    player, played = Player(3, reachable), []
    player.climbGummyBee = lambda: gummy_bee.climb(player)
    player.playRoute = lambda steps, movespeed: played.extend(steps)
    exec((Path(__file__).parents[1] / "paths" / "masks" / "gummy.py").read_text(encoding="utf-8"), {}, {"self": player})
    assert (("use", "gumdrops") in played) == reachable
    assert played.count(("down", "e")) == 1  # the cannon's; the shop is opened by its prompt


def test_a_flight_that_ends_on_the_cube_is_not_followed_by_a_jump():
    player = Player(0.8)
    player.top, player.falling = True, 0
    looks = iter([(0.8, 0.63), (0.8, 0.45), (0.8, 0.63), (0.8, 0.63), (0.8, 0.63)])  # seen, still settling, then steady
    player.look = lambda: next(looks)
    assert gummy_bee.climb(player) and player.jumps == 0
