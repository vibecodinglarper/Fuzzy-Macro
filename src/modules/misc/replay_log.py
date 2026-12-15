"""Replay recordings for AI Gather: raw frames plus what the macro saw and did.

A replay session is a folder under src/data/user/fuzzy_ai_replays/ holding
  meta.json     the runtime geometry (token crop, homography), model, labels and pattern settings
  events.jsonl  one JSON object per line: "scan" (detections, chosen target, position, timings),
                "move" (keys held and tiles walked), "walk" (interruptible walks) and "end"
  frames/       raw captured frames (no overlay), referenced by the scan events

Recording is off unless src/data/user/record_replay.json exists or FUZZY_RECORD_REPLAY=1 is set.
The JSON file may set {"fps": 3, "format": "jpg", "jpg_quality": 90, "crop": true}. With crop on
(the default) a frame keeps only the token crop the model reads; meta.json "frame_origin" says
where it sat on the screen. Every hook here swallows
its own errors, so a recording problem can never stop a gather.
"""

from __future__ import annotations

import json
import math
import os
import platform
import queue
import subprocess
import threading
import time
from pathlib import Path

try:
    import cv2
except Exception:
    cv2 = None

try:
    import numpy as np
except Exception:
    np = None

FORMAT_VERSION = 1
DEFAULT_FPS = 3.0
DEFAULT_FORMAT = "jpg"
DEFAULT_JPG_QUALITY = 90
MAX_PENDING_FRAMES = 16
RUNTIME_KEY = "_replay_session"
GLOBALS_KEY = "_replay_pattern_globals"

_local = threading.local()
_ACTIVE = set()  # open sessions


def _src_root():
    return Path(__file__).resolve().parents[2]


def control_file():
    return _src_root() / "data" / "user" / "record_replay.json"


def replays_dir():
    return _src_root() / "data" / "user" / "fuzzy_ai_replays"


def load_config():
    """The recording settings, or None when recording is off."""
    config = {}
    path = control_file()
    env_on = os.environ.get("FUZZY_RECORD_REPLAY", "").strip().lower() in ("1", "true", "yes", "on")
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8").strip()
            config = json.loads(text) if text else {}
            if not isinstance(config, dict):
                config = {}
        except Exception:
            config = {}
    elif not env_on:
        return None
    fmt = str(config.get("format", DEFAULT_FORMAT)).lower()
    return {
        "fps": max(float(config.get("fps", DEFAULT_FPS)), 0.1),
        "format": fmt if fmt in ("jpg", "png") else DEFAULT_FORMAT,
        "jpg_quality": int(config.get("jpg_quality", DEFAULT_JPG_QUALITY)),
        "crop": bool(config.get("crop", True)),
    }


def jsonable(value, depth=0):
    """Convert numpy values, tuples and sets into plain JSON types; drop what can't be converted."""
    if depth > 6:
        return None
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if np is not None:
        if isinstance(value, np.generic):
            return jsonable(value.item(), depth)
        if isinstance(value, np.ndarray):
            if value.size > 4096:
                return None
            return jsonable(value.tolist(), depth)
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            converted = jsonable(item, depth + 1)
            if converted is not None or item is None:
                out[str(key)] = converted
        return out
    if isinstance(value, (list, tuple)):
        return [jsonable(item, depth + 1) for item in value]
    if isinstance(value, (set, frozenset)):
        try:
            return sorted(jsonable(item, depth + 1) for item in value)
        except TypeError:
            return [jsonable(item, depth + 1) for item in value]
    return None


def _pattern_settings(pattern_globals):
    """The pattern's plain settings: constants, pattern_* values and field variables."""
    if not isinstance(pattern_globals, dict):
        return {}
    settings = {}
    for name, value in pattern_globals.items():
        if name.startswith("_") or callable(value):
            continue
        if isinstance(value, dict) and len(value) > 500:
            continue
        converted = jsonable(value)
        if converted is None and value is not None:
            continue
        settings[name] = converted
    return settings


def _git_commit():
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(_src_root()),
            capture_output=True,
            text=True,
            timeout=2,
        )
        return result.stdout.strip() or None
    except Exception:
        return None


class ReplaySession:
    """One gather's recording. Frames and events are written on a background thread."""

    def __init__(self, runtime, config, pattern_globals=None, root=None):
        self.config = config
        self.started = time.time()
        stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(self.started))
        prefix = str(runtime.get("replay_prefix") or "gather")
        base = Path(root) if root is not None else replays_dir()
        path = base / f"{prefix}_{stamp}"
        suffix = 1
        while path.exists():
            suffix += 1
            path = base / f"{prefix}_{stamp}_{suffix}"
        self.path = path
        (self.path / "frames").mkdir(parents=True, exist_ok=True)
        self._events = open(self.path / "events.jsonl", "a", encoding="utf-8")
        self._queue = queue.Queue()
        self._pending_frames = 0
        self._pending_lock = threading.Lock()
        self._frame_index = 0
        self._last_frame_time = None
        self.dropped_frames = 0
        self.scan_count = 0
        self.closed = False
        self._crop = _frame_crop(runtime.get("token_crop")) if config.get("crop", True) else None
        self._write_meta(runtime, pattern_globals)
        self._thread = threading.Thread(target=self._writer, name="replay-writer", daemon=True)
        self._thread.start()
        _ACTIVE.add(self)

    def _write_meta(self, runtime, pattern_globals):
        capture = runtime.get("capture") or {}
        meta = {
            "format_version": FORMAT_VERSION,
            "started": self.started,
            "started_local": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.started)),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "git_commit": _git_commit(),
            "config": self.config,
            "capture": {"width": capture.get("width"), "height": capture.get("height"), "backend": capture.get("backend")},
            # frames are cut from the screen at this (left, top), or are the whole screen when None
            "frame_origin": list(self._crop[:2]) if self._crop else None,
            "runtime": {
                key: jsonable(runtime.get(key))
                for key in (
                    "token_crop",
                    "homography",
                    "token_model_label",
                    "token_model_kind",
                    "token_model_path",
                    "token_input",
                    "token_output",
                    "token_input_width",
                    "token_input_height",
                    "token_labels",
                    "sprinkler_spots",
                    "field_dimensions",
                    "field_center",
                )
                if key in runtime
            },
            "pattern": _pattern_settings(pattern_globals),
        }
        with open(self.path / "meta.json", "w", encoding="utf-8") as handle:
            json.dump(meta, handle, indent=1)

    def _writer(self):
        while True:
            item = self._queue.get()
            if item is None:
                break
            kind, payload = item
            try:
                if kind == "event":
                    self._events.write(json.dumps(payload, separators=(",", ":")) + "\n")
                elif kind == "frame":
                    name, frame = payload
                    self._save_frame(name, frame)
                    with self._pending_lock:
                        self._pending_frames -= 1
            except Exception:
                pass
        try:
            self._events.flush()
            self._events.close()
        except Exception:
            pass

    def _save_frame(self, name, frame):
        if cv2 is None:
            return
        if frame.ndim == 3 and frame.shape[2] == 4:
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        target = str(self.path / "frames" / name)
        if self.config["format"] == "png":
            cv2.imwrite(target, frame, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        else:
            cv2.imwrite(target, frame, [cv2.IMWRITE_JPEG_QUALITY, self.config["jpg_quality"]])

    def event(self, payload):
        if not self.closed:
            self._queue.put(("event", payload))

    def maybe_frame(self, frame, now):
        """Queue the frame when the frame rate allows it. Returns its file name, or None."""
        if self.closed or np is None or not isinstance(frame, np.ndarray):
            return None
        # The rate limit runs on perf_counter: on Windows time.time() can repeat between two
        # calls, which made a frame look too soon after the previous one.
        clock = time.perf_counter()
        if self._last_frame_time is not None and clock - self._last_frame_time < 1.0 / self.config["fps"]:
            return None
        if self._crop:
            left, top, width, height = self._crop
            if frame.shape[0] < top + height or frame.shape[1] < left + width:
                # the crop doesn't fit this frame, so the saved picture would not match frame_origin
                self.dropped_frames += 1
                return None
        with self._pending_lock:
            if self._pending_frames >= MAX_PENDING_FRAMES:
                self.dropped_frames += 1
                return None
            self._pending_frames += 1
        self._last_frame_time = clock
        self._frame_index += 1
        name = f"{self._frame_index:06d}.{self.config['format']}"
        if self._crop:
            frame = frame[top:top + height, left:left + width]
        self._queue.put(("frame", (name, frame.copy())))
        return name

    def close(self, wait=True):
        if self.closed:
            return
        self.event({
            "type": "end",
            "t": time.time(),
            "scans": self.scan_count,
            "frames": self._frame_index,
            "dropped_frames": self.dropped_frames,
        })
        self.closed = True
        _ACTIVE.discard(self)
        self._queue.put(None)
        if wait:
            self._thread.join(timeout=10.0)


def _frame_crop(token_crop):
    """The token crop as whole (left, top, width, height) pixels, or None when it isn't usable."""
    try:
        left, top, width, height = (int(round(float(v))) for v in token_crop)
    except Exception:
        return None
    if left < 0 or top < 0 or width <= 0 or height <= 0:
        return None
    return left, top, width, height


# --- Hooks called from ai_gather_common ---


def note_pattern_globals(runtime, pattern_globals, state_name=None):
    """Remember the pattern's namespace (for its settings) and its name (for the folder name)."""
    try:
        if isinstance(runtime, dict) and isinstance(pattern_globals, dict):
            runtime[GLOBALS_KEY] = pattern_globals
            if state_name:
                name = str(state_name).strip("_")
                runtime["replay_prefix"] = name[:-6] if name.endswith("_state") else name
    except Exception:
        pass


def note_frame(runtime, frame):
    """Remember the frame this thread's scan is working on."""
    _local.frame = frame
    _local.frame_time = time.time()


def _session(runtime):
    session = runtime.get(RUNTIME_KEY)
    if session is not None and not session.closed:
        return session
    config = load_config()
    if config is None:
        return None
    session = ReplaySession(runtime, config, runtime.get(GLOBALS_KEY))
    runtime[RUNTIME_KEY] = session
    return session


def _detections(detections, labels):
    out = []
    for item in detections or []:
        try:
            box, class_id, confidence = item[0], item[1], item[2]
            entry = {"box": jsonable(box), "class_id": jsonable(class_id), "confidence": jsonable(confidence)}
            if isinstance(labels, dict) and class_id in labels:
                entry["name"] = labels[class_id]
            out.append(entry)
        except Exception:
            out.append(jsonable(item))
    return out


def log_scan(runtime, detections, target, labels=None):
    try:
        if not isinstance(runtime, dict):
            return
        session = _session(runtime)
        if session is None:
            return
        now = time.time()
        frame = getattr(_local, "frame", None)
        frame_name = session.maybe_frame(frame, now)
        session.scan_count += 1
        session.event({
            "type": "scan",
            "t": now,
            "frame_t": getattr(_local, "frame_time", None),
            "frame": frame_name,
            "detections": _detections(detections, labels),
            "target": jsonable(target),
            "candidates": jsonable(runtime.get("latest_targets")),
            "rejected": jsonable(runtime.get("last_rejected_tokens")),
            "candidate_count": jsonable(runtime.get("last_candidate_count")),
            "pos": [jsonable(runtime.get("current_x", 0.0)), jsonable(runtime.get("current_y", 0.0))],
            "movement_count": jsonable(runtime.get("movement_count")),
            "timing_ms": jsonable(runtime.get("last_timing_ms")),
            "anchor": jsonable(runtime.get("last_anchor")),
            "sprinkler": jsonable(runtime.get("last_sprinkler_detection")),
        })
    except Exception:
        pass


def log_move(runtime, tx, ty, segments, t0, t1, pos_before, moved):
    try:
        session = runtime.get(RUNTIME_KEY) if isinstance(runtime, dict) else None
        if session is None or session.closed:
            return
        session.event({
            "type": "move",
            "t0": t0,
            "t1": t1,
            "tx": jsonable(tx),
            "ty": jsonable(ty),
            "segments": jsonable(segments),
            "pos_before": jsonable(pos_before),
            "pos_after": [jsonable(runtime.get("current_x", 0.0)), jsonable(runtime.get("current_y", 0.0))],
            "moved": bool(moved),
            "scale": jsonable(runtime.get("last_walk_scale", 1.0)),
        })
    except Exception:
        pass


def log_walk(keys, tiles, walked, interrupted, t0, t1):
    """An interruptible walk. Its callers have no runtime in hand, so it goes to every open session."""
    try:
        if not _ACTIVE:
            return
        payload = {
            "type": "walk",
            "t0": t0,
            "t1": t1,
            "keys": jsonable(keys),
            "tiles": jsonable(tiles),
            "walked": jsonable(walked),
            "interrupted": bool(interrupted),
        }
        for session in list(_ACTIVE):
            session.event(payload)
    except Exception:
        pass


def close(runtime, wait=True):
    try:
        if not isinstance(runtime, dict):
            return
        session = runtime.pop(RUNTIME_KEY, None)
        if session is not None:
            session.close(wait=wait)
    except Exception:
        pass
