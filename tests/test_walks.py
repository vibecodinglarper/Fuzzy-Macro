"""bench.replay.walks measures where station walks really end."""
import math
from pathlib import Path

from bench.replay import walks


class FakeSession:
    def __init__(self, scans, moves):
        self.path = Path("fake")
        self.meta = {"runtime": {"token_labels": {"0": "Honey Mark Station", "1": "Blue Boost"}}}
        self.scans = scans
        self.moves = moves


def _scan(t, target=None, dets=()):
    return {"t": t, "frame_t": t, "target": target, "detections": [
        {"box": [x, y, x, y], "class_id": c, "confidence": 0.9} for x, y, c in dets]}


def test_overshoot_is_measured_and_sideways_matches_are_left_out():
    station = {"name": "Honey Mark Station", "tx": 3.0, "ty": 0.0}
    scans = [
        _scan(0.0, station),
        _scan(1.2, None, [(-1.0, 0.1, 0)]),   # overshot by a tile: k = (3 + 1) / 3
        _scan(2.0, station),
        _scan(3.2, None, [(0.0, 2.5, 0)]),    # 2.5 tiles to the side: another detection
        _scan(4.0, {"name": "Blue Boost", "tx": 3.0, "ty": 0.0}),
        _scan(5.2, None, [(-1.0, 0.0, 0)]),   # a token walk: not measured
    ]
    moves = [
        {"moved": True, "t0": 0.1, "t1": 1.0, "tx": 3.0, "ty": 0.0, "scale": 1.0},
        {"moved": True, "t0": 2.1, "t1": 3.0, "tx": 3.0, "ty": 0.0, "scale": 1.0},
        {"moved": True, "t0": 4.1, "t1": 5.0, "tx": 3.0, "ty": 0.0, "scale": 1.0},
    ]
    found = walks.station_walks(FakeSession(scans, moves), offset=lambda box: (box[0], box[1]))
    assert len(found) == 2
    assert found[0]["counted"] and math.isclose(found[0]["k"], 4.0 / 3.0)
    assert math.isclose(found[0]["along"], -1.0) and math.isclose(found[0]["across"], 0.1)
    assert not found[1]["counted"]
    text = walks.report(FakeSession(scans, moves), found)
    assert "median k 1.33 over 1 walks" in text
