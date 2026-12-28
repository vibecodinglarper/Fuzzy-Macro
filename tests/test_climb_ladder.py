"""climbLadder feels along a wall for a ladder that sticks out of it."""
import pytest

from modules.macro import navigation


class _Climber:
    """Stands at a wall; the ladder is ladder tiles along it ("w" counts up) and reaches half a tile to both sides."""
    climbLadder = navigation.NavigationMixin.climbLadder

    def __init__(self, ladder):
        self.along, self.offWall, self.ladder, self.keyboard = 0, 0, ladder, self

    def tileWalk(self, key, tiles):
        if key in "ws":
            assert self.offWall > 0, "the ladder's side is in the way along the wall itself"
            self.along += tiles if key == "w" else -tiles
        else:
            self.offWall = max(0, self.offWall + (tiles if key == "d" else -tiles))

    def walkMoves(self, key, tiles, threshold):
        assert key == "a" and self.offWall == 0 and 16 < threshold < 40
        return abs(self.along - self.ladder) <= 0.5


@pytest.mark.parametrize("ladder", (0, 1, -1, 2, -2, 3))
def test_it_finds_a_ladder_on_either_side(monkeypatch, ladder):
    monkeypatch.setattr(navigation, "is_stopped", lambda: False)
    climber = _Climber(ladder)
    assert climber.climbLadder("a", "w", "s") and climber.along == ladder


def test_it_gives_up_when_there_is_none(monkeypatch):
    monkeypatch.setattr(navigation, "is_stopped", lambda: False)
    assert not _Climber(40).climbLadder("a", "w", "s")


def test_stop_ends_the_search(monkeypatch):
    monkeypatch.setattr(navigation, "is_stopped", lambda: True)
    climber = _Climber(0)
    assert not climber.climbLadder("a", "w", "s") and climber.along == 0
