"""Walk-scale calibration for AI Gather.

AI Gather walks by time: a planned offset of n tiles holds the keys for as long as n tiles take
at the movespeed it believes. When that belief is off (a movespeed setting below the real one,
gear, a different frame rate), every walk overshoots or undershoots by the same ratio. Tokens hide
the error, since walking past one still picks it up, but Mark Stations show it: they stay where
they are, so the scan after a walk says how far the player really went.

After each walk toward a station, the next scan gives one sample of
    k = actual travel / commanded travel
from  planned = k * commanded + leftover  (leftover = where the station is after the walk).
Once there are MIN_SAMPLES, walks are scaled by 1/k (the median of the last WINDOW samples,
clamped to K_RANGE), using samples from the last MAX_AGE_S only. The samples are kept in
src/data/user/move_calibration.json and start over when the movespeed setting changes.
Set {"enabled": false} in that file to turn it off.
Every function here swallows its own errors, so calibration can never stop a gather.
"""

from __future__ import annotations

import json
import math
import statistics
import threading
import time
from pathlib import Path

MIN_SAMPLES = 5
WINDOW = 15
# Samples older than this are dropped. On the Mac the ratio was 1.38 in one session and 1.01 in
# another at the same settings, so a ratio learned in one session must not steer the next.
MAX_AGE_S = 30 * 60
K_RANGE = (0.6, 1.6)
MIN_COMMANDED = 1.0        # tiles; shorter walks are too noisy to learn from
MAX_EXTRA_WALKS = 4        # small walks after the measured one are added in; more than this, give up
MAX_LEFTOVER = 4.0         # tiles; a station farther off after the walk is probably another one
MAX_ACROSS = 1.0           # tiles; walks drift little sideways (median 0.26 on the Mac), so a station
                           # farther to the side than this is another detection, not this walk's end
SCAN_DELAY_S = 0.05        # the first scan this long after a walk ends is the one that measures it
MAX_SCAN_WAIT_S = 1.5      # give up on a walk if no scan follows it within this long
REPORT_DEVIATION = 0.1     # say so once the learned scale is off by more than this

STATION_SUFFIXES = ("Mark Station",)

PENDING_KEY = "_move_calibration_pending"
SCALE_KEY = "last_walk_scale"

_lock = threading.Lock()
_local = threading.local()  # the capture time of the frame the scanner thread is working on
_state = None  # loaded lazily: {"enabled", "movespeed", "samples", "reported"}


def is_station(name):
    return bool(name) and str(name).endswith(STATION_SUFFIXES)


def _src_root():
    return Path(__file__).resolve().parents[2]


def state_file():
    return _src_root() / "data" / "user" / "move_calibration.json"


def _load():
    global _state
    if _state is not None:
        return _state
    state = {"enabled": True, "movespeed": None, "samples": [], "times": [], "reported": False}
    try:
        path = state_file()
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8") or "{}")
            if isinstance(saved, dict):
                state["enabled"] = bool(saved.get("enabled", True))
                state["movespeed"] = saved.get("movespeed")
                samples = saved.get("samples", [])
                times = saved.get("times", [])
                pairs = [
                    (float(v), float(t)) for v, t in zip(samples, times)
                    if isinstance(v, (int, float)) and isinstance(t, (int, float))
                ][-WINDOW:]
                state["samples"] = [v for v, _ in pairs]
                state["times"] = [t for _, t in pairs]
                state["reported"] = bool(saved.get("reported", False))
    except Exception:
        pass
    _state = state
    return state


def _save(state):
    try:
        path = state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "enabled": state["enabled"],
            "movespeed": state["movespeed"],
            "samples": [round(v, 4) for v in state["samples"]],
            "times": [round(t, 1) for t in state["times"]],
            "ratio": round(_ratio(state), 4) if _ratio(state) else None,
            "reported": bool(state.get("reported")),
            "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    except Exception:
        pass


def reset_state():
    """Forget what was loaded (for tests, or after the file was edited)."""
    global _state
    with _lock:
        _state = None


def _drop_old(state, now=None):
    cutoff = (time.time() if now is None else now) - MAX_AGE_S
    keep = [i for i, t in enumerate(state["times"]) if t >= cutoff][-WINDOW:]
    state["samples"] = [state["samples"][i] for i in keep]
    state["times"] = [state["times"][i] for i in keep]


def _ratio(state):
    """Learned actual/commanded travel, or None until there are enough recent samples."""
    _drop_old(state)
    samples = state["samples"]
    if len(samples) < MIN_SAMPLES:
        return None
    return min(max(statistics.median(samples), K_RANGE[0]), K_RANGE[1])


def walk_scale(movespeed=None):
    """What to multiply a planned walk by. 1.0 until calibrated, or when turned off."""
    try:
        with _lock:
            state = _load()
            if not state["enabled"]:
                return 1.0
            if movespeed is not None and state["movespeed"] is not None and movespeed != state["movespeed"]:
                # the setting changed, so what was learned no longer applies
                state["samples"] = []
                state["times"] = []
                state["reported"] = False
            if movespeed is not None:
                state["movespeed"] = movespeed
            ratio = _ratio(state)
            return 1.0 / ratio if ratio else 1.0
    except Exception:
        return 1.0


def note_frame(now=None):
    """The scanner thread just took a frame; its scan measures walks that ended before this."""
    _local.frame_time = time.time() if now is None else now


def note_move(runtime, target, planned, commanded, t1):
    """A walk just ended. target is the scan target it set out for (runtime["latest_target"] when it
    started). It is measured on the first frame taken after it, if it went to a station."""
    try:
        pending = runtime.get(PENDING_KEY)
        runtime[PENDING_KEY] = None
        cx, cy = commanded
        to_station = isinstance(target, dict) and is_station(target.get("name"))
        if pending and not (to_station and math.hypot(cx, cy) >= MIN_COMMANDED):
            # a small walk (a sweep step) before the measuring scan: it moved the player too, so add
            # it to what was commanded; the station stays where it was planned
            if pending["extra"] < MAX_EXTRA_WALKS:
                pcx, pcy = pending["commanded"]
                pending.update(commanded=(pcx + cx, pcy + cy), t1=t1, extra=pending["extra"] + 1)
                runtime[PENDING_KEY] = pending
            return
        if not to_station:
            return
        px, py = planned
        if math.hypot(px - float(target.get("tx", 0.0)), py - float(target.get("ty", 0.0))) > 0.05:
            return  # not the walk to that target (an idle, sweep or partial move)
        if math.hypot(cx, cy) < MIN_COMMANDED:
            return
        runtime[PENDING_KEY] = {"name": target["name"], "planned": (px, py), "commanded": (cx, cy), "t1": t1, "extra": 0}
    except Exception:
        pass


def note_scan(runtime, detections, labels, offset_fn, frame_time=None):
    """Called on every scan with its detections (box, class_id, confidence). offset_fn(box) gives a
    detection's (tx, ty) tile offset from the player. frame_time defaults to the note_frame time."""
    try:
        pending = runtime.get(PENDING_KEY)
        if not pending:
            return
        frame_time = getattr(_local, "frame_time", None) if frame_time is None else frame_time
        if frame_time is None or frame_time < pending["t1"] + SCAN_DELAY_S:
            return  # this frame was taken during or right after the walk
        runtime[PENDING_KEY] = None
        if frame_time <= pending["t1"] + MAX_SCAN_WAIT_S:
            _measure(runtime, pending, detections, labels, offset_fn)
    except Exception:
        pass


def _measure(runtime, pending, detections, labels, offset_fn):
    labels = labels or {}
    leftovers = []
    for box, class_id, _confidence in detections or []:
        if labels.get(class_id) != pending["name"]:
            continue
        rx, ry = offset_fn(box)
        if math.hypot(rx, ry) <= MAX_LEFTOVER:
            leftovers.append((rx, ry))
    if not leftovers:
        return
    rx, ry = min(leftovers, key=lambda r: math.hypot(*r))
    px, py = pending["planned"]
    cx, cy = pending["commanded"]
    length = math.hypot(px, py)
    if length > 0 and abs(-rx * py / length + ry * px / length) > MAX_ACROSS:
        return
    # planned - leftover = k * commanded, solved for k by least squares
    k = ((px - rx) * cx + (py - ry) * cy) / (cx * cx + cy * cy)
    if not (0.3 <= k <= 2.5):
        return  # probably matched a different station
    with _lock:
        state = _load()
        state["samples"].append(k)
        state["times"].append(time.time())
        _drop_old(state)
        ratio = _ratio(state)
        report = ratio is not None and abs(ratio - 1.0) > REPORT_DEVIATION and not state.get("reported")
        if report:
            state["reported"] = True
        _save(state)
    runtime["move_calibration_ratio"] = ratio
    if report:
        # On the Mac the error came from reading distances off the screen, not the movespeed setting:
        # travel walks were right at the same setting. So no movespeed advice here.
        print(
            f"[AI Gather] Walks toward Mark Stations go {ratio:.2f}x the distance read from the screen, "
            f"so AI Gather walks are now scaled by {1.0 / ratio:.2f}. "
            "Keep the movespeed setting that makes travel land in fields."
        )
