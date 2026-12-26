"""The search for Mondo Chick after its health bar left the screen."""
from types import SimpleNamespace

import pytest

from modules.macro import mondo


class Player(mondo.MondoMixin):
    """Walks on a flat field; the bar shows while mondo is within view of the player."""

    def __init__(self, monkeypatch, start, view=6, defeatedAfter=None):
        self.now, self.position, self.furthest, self.fought = 0.0, list(start), 0, 0
        self.view, self.defeatedAfter = view, defeatedAfter
        self.robloxWindow = SimpleNamespace(mx=0, my=0, mw=1920, mh=1080)
        self.keyboard = SimpleNamespace(multiTileWalk=self.walk, walk=lambda *_args: None)
        monkeypatch.setattr(mondo, "time", SimpleNamespace(monotonic=lambda: self.now))
        monkeypatch.setattr(mondo, "is_stopped", lambda: False)
        monkeypatch.setattr(mondo, "paused_seconds", lambda: 0)
        monkeypatch.setattr(mondo, "datetime", SimpleNamespace(now=lambda _zone: SimpleNamespace(minute=2, second=0)))
        monkeypatch.setattr(mondo, "mouse", SimpleNamespace(
            moveTo=lambda *_args: None, mouseDown=lambda: None, mouseUp=lambda: None))

    def walk(self, keys, tiles):
        for key in keys:
            self.position[0 if key in "ad" else 1] += tiles if key in "ds" else -tiles
        self.furthest = max(self.furthest, *map(abs, self.position))
        self.now += tiles / 7

    def placeSprinkler(self):
        return True

    def checkPauseAndWait(self):
        return False

    def blueTextScreen(self):
        self.now += 0.3

    def blueTextImageSearch(self, text, screen=None):
        return text != "died" and self.defeatedAfter is not None and self.fought >= self.defeatedAfter

    def mondoFrame(self):
        return None

    def mondoSprinkler(self):
        return 0, 0

    def mondoHealthBar(self, _frame, _withGreen):
        return (960, 540) if max(map(abs, self.position)) <= self.view else None

    def mondoGoTo(self, x, y, offsetX=0, offsetY=0):
        self.fought += (x, y) == (960, 540)
        self.position = [0, 0]


@pytest.mark.parametrize("start", [(9, 0), (-9, 0), (8, 8), (0, -10)])
def test_mondo_just_out_of_view_is_found_again(monkeypatch, start):
    player = Player(monkeypatch, start, defeatedAfter=3)
    assert player.mondoFight() == "defeated"
    assert player.furthest <= 20  # the search stays around the field


def test_a_search_gives_up_after_a_minute(monkeypatch):
    player = Player(monkeypatch, (0, 0), view=-1)
    assert player.mondoFight() == "lost"
    assert 60 <= player.now < 90
