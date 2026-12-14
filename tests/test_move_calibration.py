"""Walk-scale calibration: learns actual/commanded travel from Mark Stations and scales walks."""

import json
import math

import numpy as np

from modules.misc import ai_gather_common as agc
from modules.misc import move_calibration as mc

LABELS = {0: "Honey Mark Station", 1: "Blue Boost"}


def _offset(box):
    # boxes here hold the tile offset directly: (tx, ty, tx, ty)
    return box[0], box[1]


def _walk_and_measure(runtime, k_true, planned, now, name="Honey Mark Station", class_id=0):
    """One walk toward a station that really is at `planned`, when the player travels k_true per commanded tile."""
    scale = mc.walk_scale(29)
    target = {"name": name, "tx": planned[0], "ty": planned[1]}
    commanded = (planned[0] * scale, planned[1] * scale)
    mc.note_move(runtime, target, planned, commanded, now)
    travelled = (commanded[0] * k_true, commanded[1] * k_true)
    left = (planned[0] - travelled[0], planned[1] - travelled[1])
    mc.note_scan(runtime, [((left[0], left[1], left[0], left[1]), class_id, 0.9)], LABELS, _offset, frame_time=now + 0.1)
    return scale


def test_learns_and_corrects_overshoot():
    runtime = {}
    scales = [_walk_and_measure(runtime, 1.38, (3.0, -2.0), float(i)) for i in range(mc.MIN_SAMPLES + 3)]
    assert scales[: mc.MIN_SAMPLES] == [1.0] * mc.MIN_SAMPLES
    assert math.isclose(mc.walk_scale(29), 1 / 1.38, rel_tol=1e-6)
    # once corrected, the walks land on the station and the estimate stays put
    assert math.isclose(scales[-1], 1 / 1.38, rel_tol=1e-6)
    saved = json.loads(mc.state_file().read_text())
    assert saved["movespeed"] == 29 and math.isclose(saved["ratio"], 1.38, rel_tol=1e-3)


def test_tokens_short_walks_and_far_matches_are_ignored():
    runtime = {}
    for i in range(10):
        _walk_and_measure(runtime, 1.4, (3.0, 0.0), float(i), name="Blue Boost", class_id=1)  # not a station
        _walk_and_measure(runtime, 1.4, (0.5, 0.0), float(i) + 0.5)  # too short
    assert mc.walk_scale(29) == 1.0
    mc.note_move(runtime, {"name": "Honey Mark Station", "tx": 3.0, "ty": 0.0}, (3.0, 0.0), (3.0, 0.0), 20.0)
    mc.note_scan(runtime, [((6.0, 0.0, 6.0, 0.0), 0, 0.9)], LABELS, _offset, frame_time=20.1)  # 6 tiles off: another station
    assert mc._load()["samples"] == []


def test_small_walks_before_the_scan_are_added_in():
    runtime = {}
    target = {"name": "Honey Mark Station", "tx": 4.0, "ty": 0.0}
    mc.note_move(runtime, target, (4.0, 0.0), (4.0, 0.0), 1.0)
    mc.note_move(runtime, None, (0.2, 0.0), (0.2, 0.0), 1.03)  # a sweep step
    mc.note_scan(runtime, [((-1.0, 0.0, -1.0, 0.0), 0, 0.9)], LABELS, _offset, frame_time=1.05)  # too soon: waits
    assert runtime[mc.PENDING_KEY] is not None
    # the player went 1.25 x 4.2 = 5.25 tiles, so the station is 1.25 behind
    mc.note_scan(runtime, [((-1.25, 0.0, -1.25, 0.0), 0, 0.9)], LABELS, _offset, frame_time=1.2)
    assert runtime[mc.PENDING_KEY] is None
    assert math.isclose(mc._load()["samples"][0], 1.25, rel_tol=1e-6)


def test_movespeed_change_starts_over_and_off_switch(tmp_path):
    runtime = {}
    for i in range(mc.MIN_SAMPLES):
        _walk_and_measure(runtime, 1.3, (3.0, 1.0), float(i))
    assert mc.walk_scale(29) != 1.0
    assert mc.walk_scale(40) == 1.0  # setting changed
    mc.state_file().write_text(json.dumps({"enabled": False, "samples": [1.5] * 10}))
    mc.reset_state()
    assert mc.walk_scale(40) == 1.0


def test_walk_tracked_scales_the_keys_not_the_position():
    class Keyboard:
        ws = 29

        def __init__(self):
            self.waits = []

        def keyDown(self, key, _pause=False):
            pass

        def keyUp(self, key, _pause=False):
            pass

        def tileWait(self, tiles):
            self.waits.append(tiles)

    state = mc._load()
    state["movespeed"] = 29
    state["samples"] = [1.25] * mc.MIN_SAMPLES
    state["times"] = [mc.time.time()] * mc.MIN_SAMPLES
    runtime = {"current_x": 0.0, "current_y": 0.0, "movement_count": 0, "latest_target": None}
    keyboard = Keyboard()
    assert agc.walk_tracked(runtime, keyboard, 0.0, 4.0, "w", "s", "a", "d")
    assert math.isclose(sum(keyboard.waits), 4.0 / 1.25)
    assert runtime["current_y"] == 4.0
    assert runtime[mc.SCALE_KEY] == 1 / 1.25


def test_hooks_never_raise():
    runtime = {mc.PENDING_KEY: {"bad": 1}}
    mc.note_scan(runtime, [(None, 0, 0.9)], LABELS, _offset, frame_time=5.0)
    mc.note_move(None, None, None, None, None)
    mc.note_scan(None, None, None, None)
    assert agc.detection_offset({"token_crop": (0, 0, 992, 480), "homography": np.eye(3)}, (0, 0, 10, 10)) == (5.0, -20.0)


def test_report_prints_once_and_gives_no_movespeed_advice(capsys):
    runtime = {}
    for i in range(mc.MIN_SAMPLES + 4):
        _walk_and_measure(runtime, 1.38, (3.0, -2.0), float(i))
    out = capsys.readouterr().out
    assert out.count("[AI Gather]") == 1
    assert "movespeed setting (" not in out
    assert json.loads(mc.state_file().read_text())["reported"] is True


def test_old_samples_expire(monkeypatch):
    runtime = {}
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(mc.time, "time", lambda: clock["now"])
    for i in range(mc.MIN_SAMPLES + 1):
        _walk_and_measure(runtime, 1.38, (3.0, -2.0), float(i))
    assert mc.walk_scale(29) < 1.0
    clock["now"] += mc.MAX_AGE_S + 1  # a later session
    assert mc.walk_scale(29) == 1.0
    saved = json.loads(mc.state_file().read_text())
    assert len(saved["times"]) == len(saved["samples"])


def test_a_station_far_to_the_side_is_not_a_sample():
    runtime = {}
    for i in range(mc.MIN_SAMPLES + 2):
        target = {"name": "Honey Mark Station", "tx": 4.0, "ty": 0.0}
        mc.note_move(runtime, target, (4.0, 0.0), (4.0, 0.0), float(i))
        # straight ahead it ended right, but the only station seen is 3 tiles to the side
        mc.note_scan(runtime, [((0.0, 3.0, 0.0, 3.0), 0, 0.9)], LABELS, _offset, frame_time=i + 0.1)
    assert mc._load()["samples"] == []
