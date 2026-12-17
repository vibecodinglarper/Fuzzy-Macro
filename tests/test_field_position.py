import math
import threading
import time
from types import SimpleNamespace

import pytest

from modules.misc import ai_gather_common as agc
from modules.misc import field_position as fp


def _walk(runtime, dx, dy, start, seconds):
    track = fp.walks(runtime)
    track.start(dx, dy, start)
    track.stop(start + seconds)
    fp.count(runtime, dx, dy)


def _runtime(x=0.0, y=0.0):
    return {"current_x": x, "current_y": y, "scan_lock": threading.Lock()}


def test_without_walks_the_position_is_the_position():
    assert fp.at(_runtime(1.0, 2.0), 100.0) == (1.0, 2.0)
    assert fp.at(_runtime(1.0, 2.0), None) == (1.0, 2.0)


def test_a_picture_from_halfway_is_placed_halfway():
    runtime = _runtime(1.0, 0.0)
    _walk(runtime, 4.0, 0.0, 100.0, 1.0)
    assert runtime["current_x"] == 5.0
    assert fp.at(runtime, 100.0)[0] == pytest.approx(1.0)
    assert fp.at(runtime, 100.5 + fp.LAG)[0] == pytest.approx(3.0)
    assert fp.at(runtime, 102.0)[0] == pytest.approx(5.0)


def test_the_position_moves_along_during_a_walk():
    runtime = _runtime()
    fp.walks(runtime).start(0.0, 7.0, 100.0)
    assert runtime["current_y"] == 0.0
    assert fp.at(runtime, 100.5 + fp.LAG)[1] == pytest.approx(0.5 * fp.USUAL_SPEED)
    assert fp.at(runtime, 109.0)[1] == pytest.approx(7.0)  # never past the end


def test_the_speed_is_learned():
    runtime = _runtime()
    for number in range(20):
        _walk(runtime, 5.0, 0.0, 100.0 + number * 2, 1.0)
    assert fp.walks(runtime).speed == pytest.approx(5.0, abs=0.1)


def test_a_sighting_made_on_the_move_puts_the_position_right():
    runtime = _runtime(1.0, 0.0)  # really at 0, 0
    runtime["locked_target"] = {"name": "Focus", "future_x": 6.0, "future_y": 2.0}
    runtime["latest_targets"] = [{"name": "Focus", "future_x": 6.0, "future_y": 2.0}]
    _walk(runtime, 4.0, 0.0, 100.0, 1.0)
    # halfway, at 2 tiles, the sprinkler was 2 tiles to the left
    assert fp.sprinkler_seen(runtime, (0.0, 0.0), (-2.0, 0.0), 100.5 + fp.LAG) == pytest.approx((-1.0, 0.0))
    assert runtime["current_x"] == pytest.approx(4.0)
    assert runtime["locked_target"]["future_x"] == pytest.approx(5.0)
    assert runtime["latest_targets"][0]["future_x"] == pytest.approx(5.0)


def test_a_sighting_during_a_walk_survives_its_end():
    runtime = _runtime(1.0, 0.0)
    track = fp.walks(runtime)
    track.start(4.0, 0.0, 100.0)
    track.speed = 4.0
    fp.sprinkler_seen(runtime, (0.0, 0.0), (-2.0, 0.0), 100.5 + fp.LAG)
    track.stop(101.0)
    fp.count(runtime, 4.0, 0.0)
    assert runtime["current_x"] == pytest.approx(4.0)


def test_the_anchor_works_as_before_for_patterns_without_walks_on_record():
    runtime = _runtime(9.0, 9.0)
    runtime["latest_target"] = {"future_x": 1.0, "future_y": 1.0}
    assert agc.apply_sprinkler_anchor_result(runtime, (1.0, 2.0, 2.2, "Supreme", 0.9), max_passive_distance=8.0)
    assert (runtime["current_x"], runtime["current_y"]) == (-1.0, -2.0)
    assert runtime["latest_target"]["future_x"] == 1.0
    running = {"field_drift_compensation": True, "use_sprinkler_model": True, "anchor_refresh_interval": 0.75}
    moving = {"sprinkler_session": object(), "movement_active": True}
    assert not agc.sprinkler_anchor_should_run(moving, **running)
    fp.walks(moving)
    assert agc.sprinkler_anchor_should_run(moving, **running)


def test_walking_keeps_the_walk_on_record(monkeypatch):
    runtime = {**_runtime(), "movement_count": 0}
    keyboard = SimpleNamespace(ws=28, keyDown=lambda *a: None, keyUp=lambda *a: None, tileWait=lambda tiles: time.sleep(tiles / 50))
    monkeypatch.setattr(agc.move_calibration, "walk_scale", lambda _ws: 1.0)
    began = time.time()
    assert agc.walk_tracked(runtime, keyboard, 3.0, -1.0, "w", "s", "a", "d")
    assert (runtime["current_x"], runtime["current_y"]) == (3.0, -1.0)
    assert fp.at(runtime, began) == pytest.approx((0.0, 0.0), abs=0.05)
    assert fp.at(runtime, time.time() + 1) == pytest.approx((3.0, -1.0))
    corner = fp.walks(runtime).corners[1]
    assert corner[1:] == pytest.approx((1.0, -1.0))  # the slanted part comes first


def test_since_is_what_was_walked_after_the_picture():
    runtime = _runtime()
    now = time.time()
    _walk(runtime, 2.0, 0.0, now - 1.0, 0.5)
    assert fp.since(runtime, now - 1.0) == pytest.approx((2.0, 0.0))
    assert math.hypot(*fp.since(runtime, now)) == pytest.approx(0.0)


def test_the_walk_home_starts_at_the_sprinkler(monkeypatch):
    walked = []
    monkeypatch.setattr(agc, "tile_walk", lambda keyboard, key, tiles: walked.append(([key], round(tiles, 2))))
    monkeypatch.setattr(agc, "tile_multi_walk", lambda keyboard, keys, tiles: walked.append((list(keys), round(tiles, 2))))
    monkeypatch.setattr(agc.move_calibration, "walk_scale", lambda speed: 1.0)
    keys = ("w", "s", "a", "d")
    runtime = {"current_x": 5.0, "current_y": 0.0}
    agc.shutdown_runtime(runtime, lambda *_: None)
    assert (runtime["current_x"], runtime["current_y"]) == (0.0, 0.0)
    there = agc.movement_segments(5.0, 0.0, *keys)[0][1]
    assert agc.walk_back_to_sprinkler(runtime, None, keys)
    assert walked == [(agc.movement_segments(-5.0, 0.0, *keys)[0][1], 5.0)] and walked[0][0] != there
    assert not agc.walk_back_to_sprinkler(runtime, None, keys)  # once per gather
    runtime["left_at"] = (200.0, 0.0)  # nonsense stays unwalked
    assert not agc.walk_back_to_sprinkler(runtime, None, keys)
