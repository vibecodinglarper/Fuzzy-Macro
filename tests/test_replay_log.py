"""Replay recording: hooks in ai_gather_common write a session the loader can read back."""

import json

import numpy as np
import pytest

from modules.misc import ai_gather_common as agc
from modules.misc import replay_log
from bench.replay.__main__ import summarise
from bench.replay.load import Session, find_sessions


class FakeKeyboard:
    def __init__(self):
        self.log = []

    def keyDown(self, key, _pause=False):
        self.log.append(("down", key))

    def keyUp(self, key, _pause=False):
        self.log.append(("up", key))

    def tileWait(self, tiles):
        self.log.append(("wait", tiles))


@pytest.fixture
def replay_root(tmp_path, monkeypatch):
    user = tmp_path / "user"
    user.mkdir()
    monkeypatch.setattr(replay_log, "control_file", lambda: user / "record_replay.json")
    monkeypatch.setattr(replay_log, "replays_dir", lambda: user / "fuzzy_ai_replays")
    monkeypatch.delenv("FUZZY_RECORD_REPLAY", raising=False)
    return user


def _runtime():
    return {
        "capture": {"width": 1364, "height": 732},
        "token_crop": (186, 128, 992, 480),
        "homography": np.eye(3, dtype=np.float64),
        "token_model_label": "Standard",
        "token_model_kind": "onnx",
        "token_labels": {0: "Blue Boost", 1: "Haste"},
        "current_x": 0.0,
        "current_y": 0.0,
        "movement_count": 0,
        "last_timing_ms": {"inference": 40.0, "total": 55.0},
    }


def _pattern_globals():
    return {"width": 5, "size": 1.0, "CONFIDENCE_THRESHOLD": 0.3, "IGNORED_TOKENS": {"Haste"}, "self": object(), "_private": 1}


def test_off_without_control_file(replay_root):
    runtime = _runtime()
    replay_log.note_frame(runtime, np.zeros((732, 1364, 3), np.uint8))
    agc.publish_live_overlay(runtime, False, [((0, 0, 10, 10), 0, 0.9)], None, {}, set())
    assert replay_log.RUNTIME_KEY not in runtime
    assert not (replay_root / "fuzzy_ai_replays").exists()


def test_session_round_trip(replay_root):
    (replay_root / "record_replay.json").write_text(json.dumps({"fps": 1000, "format": "png", "crop": False}))
    runtime = agc.get_runtime_state(None, "_fuzzy_ai_gather_state", "_STATE", {"_STATE": _runtime(), **_pattern_globals()})

    frame = np.random.default_rng(0).integers(0, 255, (732, 1364, 4), dtype=np.uint8)
    replay_log.note_frame(runtime, frame)
    detections = [((10.0, 20.0, 30.0, 40.0), 0, np.float32(0.91)), ((50.0, 60.0, 70.0, 80.0), 1, 0.5)]
    target = {"name": "Blue Boost", "box": (10.0, 20.0, 30.0, 40.0), "tx": 1.5, "ty": -2.0, "score": np.float64(3.2)}
    agc.publish_live_overlay(runtime, False, detections, target, runtime["token_labels"], set())

    keyboard = FakeKeyboard()
    assert agc.walk_tracked(runtime, keyboard, 1.5, -2.0, "w", "s", "a", "d")
    agc.interruptible_tile_walk(keyboard, ["w"], 0.3)
    agc.shutdown_runtime(runtime, lambda *a, **k: None)

    sessions = find_sessions(replay_root / "fuzzy_ai_replays")
    assert len(sessions) == 1
    assert sessions[0].name.startswith("fuzzy_ai_gather_")
    session = Session(sessions[0])

    assert session.meta["runtime"]["token_crop"] == [186, 128, 992, 480]
    assert session.meta["runtime"]["homography"][0] == [1.0, 0.0, 0.0]
    assert session.meta["pattern"]["width"] == 5
    assert session.meta["pattern"]["IGNORED_TOKENS"] == ["Haste"]
    assert "self" not in session.meta["pattern"] and "_private" not in session.meta["pattern"]

    kinds = [event["type"] for event in session.events]
    assert kinds == ["scan", "move", "walk", "end"]
    scan = session.scans[0]
    assert scan["detections"][0] == {"box": [10.0, 20.0, 30.0, 40.0], "class_id": 0, "confidence": pytest.approx(0.91), "name": "Blue Boost"}
    assert scan["target"]["name"] == "Blue Boost"
    assert scan["timing_ms"]["inference"] == 40.0

    saved = session.load_frame(scan)
    assert saved.shape == (732, 1364, 3)
    assert np.array_equal(saved, frame[:, :, :3])  # PNG is lossless; alpha dropped

    move = session.moves[0]
    assert move["pos_before"] == [0.0, 0.0] and move["pos_after"] == [1.5, -2.0]
    assert move["segments"][0][0] == "diagonal"
    assert session.events[-1]["scans"] == 1 and session.events[-1]["frames"] == 1
    assert "1 scans" in summarise(session)


def test_frame_rate_cap(replay_root):
    (replay_root / "record_replay.json").write_text(json.dumps({"fps": 0.5}))
    runtime = _runtime()
    for _ in range(3):
        replay_log.note_frame(runtime, np.zeros((732, 1364, 3), np.uint8))
        agc.publish_live_overlay(runtime, False, [], None, {}, set())
    replay_log.close(runtime)
    session = Session(find_sessions(replay_root / "fuzzy_ai_replays")[0])
    assert [bool(scan["frame"]) for scan in session.scans] == [True, False, False]
    assert session.scans[0]["frame"].endswith(".jpg")


def test_frames_cut_to_token_crop(replay_root):
    (replay_root / "record_replay.json").write_text(json.dumps({"fps": 1e9, "format": "png"}))
    runtime = _runtime()
    frame = np.random.default_rng(1).integers(0, 255, (732, 1364, 3), dtype=np.uint8)
    replay_log.note_frame(runtime, frame)
    agc.publish_live_overlay(runtime, False, [], None, {}, set())
    replay_log.note_frame(runtime, np.zeros((100, 100, 3), np.uint8))  # too small for the crop: skipped
    agc.publish_live_overlay(runtime, False, [], None, {}, set())
    replay_log.close(runtime)
    session = Session(find_sessions(replay_root / "fuzzy_ai_replays")[0])
    assert session.meta["frame_origin"] == [186, 128]
    assert np.array_equal(session.load_frame(session.scans[0]), frame[128:608, 186:1178])
    assert session.scans[1]["frame"] is None
    assert session.events[-1]["dropped_frames"] == 1


def test_start_runtime_keeps_pattern_settings(replay_root):
    runtime = agc.get_runtime_state(None, "_blooms_ai_state", "_STATE", {"_STATE": {}, "width": 3})
    agc.start_runtime(runtime, lambda: {"capture": {}}, lambda *a, **k: None, lambda: "ready")
    assert runtime["ready"]
    assert runtime[replay_log.GLOBALS_KEY]["width"] == 3
    assert runtime["replay_prefix"] == "blooms_ai"


def test_hooks_never_raise(replay_root):
    (replay_root / "record_replay.json").write_text("not json")
    runtime = _runtime()
    replay_log.note_frame(runtime, "not a frame")
    agc.publish_live_overlay(runtime, False, [object()], object(), None, set())
    replay_log.log_scan(None, None, None)
    replay_log.close(runtime)
    session = Session(find_sessions(replay_root / "fuzzy_ai_replays")[0])
    assert session.meta["config"]["format"] == "jpg"
