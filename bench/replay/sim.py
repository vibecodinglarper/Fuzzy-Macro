"""Offline evaluation of target pickers against a recording.

Two checks:

decision_replay  Each recorded scan goes to the picker with the recorded geometry and position.
                 Exact, but it only says what the picker would have chosen next, not what that
                 would have led to.

simulate         Tokens become tracks in field coordinates (where and when each was seen), and a
                 simulated player walks to whatever the picker chooses. This estimates collection
                 under a different policy. It is an estimate: the recording only shows tokens near
                 the real player, and token lifetimes past what the camera saw are assumed.

Stations (Mark Stations, Blooms, targets) are places to stand in, not pickups: Fuzzy walks into one
and stays while it is the best choice. They are never collected; time spent inside one is counted
and can be valued per second in the value table ("stations_per_s").
"""

from __future__ import annotations

import math
import statistics

from bench.replay import geometry
from bench.replay.pickers import Candidate

# Classes that stay on the field while the player stands in them.
STATION_SUFFIXES = ("Mark Station",)
STATION_NAMES = {"Bloom", "Activated Target", "Unactivated Target", "Fully Collected Target", "Precise Mark Target"}


def is_station(name):
    return bool(name) and (name in STATION_NAMES or name.endswith(STATION_SUFFIXES))

DEFAULT_SIM = {
    "collect_radius": 0.9,       # tiles; the player picks a token up within this distance
    "assoc_radius": 0.9,         # tiles; sightings closer than this are the same token
    "assoc_per_tile": 0.0,       # extra match radius per tile of distance from the player
    "assoc_gap_s": 1.0,          # seconds a token may go unseen and still be the same track
    "min_sightings": 2,          # drop one-frame detections
    "lifetime_s": 8.0,           # assumed lifetime when the recording can't show the end
    "view_radius": 7.0,          # tiles around the simulated player it can see tokens in
    "station_radius": 1.0,       # tiles; standing this close to a station counts as being in it
    "left_view_distance": 5.5,   # a track that ends this far from the real player left the view
    "step_s": 0.05,
    "speed_tiles_per_s": None,   # None = measure from the recording's moves
    # Experiments for the sim's optimism (off by default, so earlier numbers don't change):
    "visible_only": False,       # offer the picker only tracks the real camera saw in the latest scan
    "move_overhead_s": None,     # pause at each new target (stop and scan); "auto" = measured, or seconds
    "commit_moves": False,       # finish each walk before looking again, then stand still for move_overhead_s, like the macro
}


class Track:
    __slots__ = ("id", "name", "class_id", "confidence", "x", "y", "first", "last", "sightings", "collected_in_recording", "expires", "station", "last_x", "last_y", "last_rel", "_sx", "_sy", "seen")

    def __init__(self, track_id, name, class_id, confidence, x, y, t):
        self.id = track_id
        self.name = name
        self.class_id = class_id
        self.confidence = confidence
        self.x = x
        self.y = y
        self._sx = x
        self._sy = y
        self.first = t
        self.last = t
        self.sightings = 1
        self.collected_in_recording = False
        self.expires = t
        self.station = is_station(name)
        self.last_x = x
        self.last_y = y
        self.last_rel = None
        self.seen = {t}  # scan times the real camera saw it

    def add(self, x, y, t, confidence):
        self.sightings += 1
        self.seen.add(t)
        self._sx += x
        self._sy += y
        self.x = self._sx / self.sightings
        self.y = self._sy / self.sightings
        self.last = t
        self.last_x = x
        self.last_y = y
        self.confidence = max(self.confidence, confidence)


def _scan_time(scan):
    return scan.get("frame_t") or scan["t"]


def _labels(runtime, scan_det):
    return scan_det.get("name") or runtime["token_labels"].get(int(scan_det["class_id"]))


def build_tracks(session, params=None):
    params = dict(DEFAULT_SIM, **(params or {}))
    runtime = geometry.recorded_runtime(session.meta)
    tracks = []
    open_tracks = []
    for scan in session.scans:
        t = _scan_time(scan)
        px, py = scan.get("pos") or (0.0, 0.0)
        open_tracks = [tr for tr in open_tracks if t - tr.last <= params["assoc_gap_s"]]
        claimed = set()
        for det in scan.get("detections") or []:
            name = _labels(runtime, det)
            if not name:
                continue
            tx, ty = geometry.box_offset(runtime, det["box"])
            fx, fy = px + tx, py + ty
            best = None
            # far detections jitter more on the field, so the match radius grows with distance
            best_d = params["assoc_radius"] + params["assoc_per_tile"] * math.hypot(tx, ty)
            for tr in open_tracks:
                if tr.name != name or tr.id in claimed:
                    continue
                d = math.hypot(tr.x - fx, tr.y - fy)
                if d <= best_d:
                    best, best_d = tr, d
            if best is None:
                best = Track(len(tracks), name, int(det["class_id"]), float(det["confidence"]), fx, fy, t)
                tracks.append(best)
                open_tracks.append(best)
            else:
                best.add(fx, fy, t, float(det["confidence"]))
            best.last_rel = math.hypot(tx, ty)
            claimed.add(best.id)

    tracks = [tr for tr in tracks if tr.sightings >= params["min_sightings"]]
    positions = [(_scan_time(scan), tuple(scan.get("pos") or (0.0, 0.0))) for scan in session.scans]
    paths = _recorded_path(session)
    reach = params["collect_radius"] * 1.5
    for tr in tracks:
        if tr.station:
            # a station is there for as long as the camera saw it; it is never picked up
            tr.expires = tr.last + 0.2
            continue
        # Picked up if it was last seen (nearly) under the player, or the real player's walk passed
        # over where it was last seen soon after. Tokens near the player hide under the character,
        # and walks pick tokens up between scans, so the scan positions alone undercount.
        under_player = tr.last_rel is not None and tr.last_rel <= reach
        walked_over = any(
            _segment_distance(tr.last_x, tr.last_y, a, b) <= reach
            for t0, t1, a, b in paths
            if t1 >= tr.last - 0.1 and t0 <= tr.last + params["assoc_gap_s"]
        )
        tr.collected_in_recording = under_player or walked_over
        at_end = [pos for t, pos in positions if t <= tr.last][-1:]
        left_view = bool(at_end) and math.hypot(tr.x - at_end[0][0], tr.y - at_end[0][1]) >= params["left_view_distance"]
        if tr.collected_in_recording or left_view:
            tr.expires = max(tr.last, tr.first + params["lifetime_s"])
        else:
            tr.expires = tr.last + 0.2
    return tracks


def _recorded_path(session):
    """The real player's movement as (t0, t1, start, end) segments: each move, plus standing still between."""
    segments = []
    for move in session.moves:
        start = move.get("pos_before")
        end = move.get("pos_after")
        if start is None or end is None or move.get("t0") is None or move.get("t1") is None:
            continue
        segments.append((move["t0"], move["t1"], tuple(start), tuple(end)))
    for scan in session.scans:
        t = _scan_time(scan)
        pos = tuple(scan.get("pos") or (0.0, 0.0))
        segments.append((t, t, pos, pos))
    return segments


def _segment_distance(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 1e-12:
        return math.hypot(px - ax, py - ay)
    u = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + u * dx), py - (ay + u * dy))


def measured_speed(session):
    speeds = []
    for move in session.moves:
        dist = math.hypot(move.get("tx") or 0.0, move.get("ty") or 0.0)
        duration = (move.get("t1") or 0.0) - (move.get("t0") or 0.0)
        if move.get("moved") and dist >= 0.5 and duration > 0.05:
            speeds.append(dist / duration)
    return statistics.median(speeds) if speeds else None


def measured_move_overhead(session):
    """Median pause between one move ending and the next starting (scan and decide), in seconds."""
    moves = sorted((m for m in session.moves if m.get("t0") is not None and m.get("t1") is not None), key=lambda m: m["t0"])
    gaps = [b["t0"] - a["t1"] for a, b in zip(moves, moves[1:]) if 0.0 <= b["t0"] - a["t1"] <= 2.0]
    return statistics.median(gaps) if gaps else 0.0


def token_value(values, name):
    classes = values.get("classes", {}) or {}
    return float(classes.get(name, values.get("default", 1.0)))


def station_value(values, name):
    return float((values.get("stations_per_s", {}) or {}).get(name, 0.0))


def _stations_here(tracks, t, x, y, radius):
    """The station tracks the player at (x, y) stands in at time t, one per class."""
    here = {}
    for tr in tracks:
        if tr.station and tr.first <= t <= tr.expires and math.hypot(tr.x - x, tr.y - y) <= radius:
            here.setdefault(tr.name, tr)
    return here


def recorded_estimate(session, tracks, values, params=None):
    params = dict(DEFAULT_SIM, **(params or {}))
    collected = [tr for tr in tracks if tr.collected_in_recording]
    walked = sum(math.hypot(m.get("tx") or 0.0, m.get("ty") or 0.0) for m in session.moves if m.get("moved"))
    station_s = 0.0
    value = sum(token_value(values, tr.name) for tr in collected)
    stations = [tr for tr in tracks if tr.station]
    scans = session.scans
    for scan, nxt in zip(scans, scans[1:]):
        t = _scan_time(scan)
        dt = min(max(_scan_time(nxt) - t, 0.0), 1.0)
        x, y = scan.get("pos") or (0.0, 0.0)
        here = _stations_here(stations, t, x, y, params["station_radius"])
        if here:
            station_s += dt
            value += dt * sum(station_value(values, name) for name in here)
    return {
        "policy": "recorded run",
        "collected": len(collected),
        "value": value,
        "walked": walked,
        "wasted": None,
        "idle_s": None,
        "station_s": station_s,
    }


def simulate(session, picker, values, tracks=None, params=None):
    params = dict(DEFAULT_SIM, **(params or {}))
    tracks = tracks if tracks is not None else build_tracks(session, params)
    scans = session.scans
    if not scans:
        return {"policy": picker.name, "collected": 0, "value": 0.0, "walked": 0.0, "wasted": 0.0, "idle_s": 0.0, "station_s": 0.0}
    speed = params["speed_tiles_per_s"] or measured_speed(session) or 5.0
    start = _scan_time(scans[0])
    end = _scan_time(scans[-1])
    replan_times = sorted({_scan_time(scan) for scan in scans})
    overhead = params.get("move_overhead_s")
    overhead = measured_move_overhead(session) if overhead == "auto" else float(overhead or 0.0)
    visible_only = bool(params.get("visible_only"))
    commit = bool(params.get("commit_moves"))
    walking_to = None  # with commit_moves: where the current walk ends
    paused_until = None

    x = y = 0.0
    collected = set()
    target = None
    leg = 0.0
    walked = wasted = idle = station_s = 0.0
    value = 0.0
    stations = [tr for tr in tracks if tr.station]
    replan_index = 0
    t = start
    step = params["step_s"]
    while t <= end:
        replan = False
        while replan_index < len(replan_times) and replan_times[replan_index] <= t:
            replan_index += 1
            replan = True
        if commit and walking_to is not None and math.hypot(walking_to[0] - x, walking_to[1] - y) <= 1e-6:
            walking_to = None
            if target is not None:
                wasted += leg  # the token was gone by the time the walk ended
            leg = 0.0
            target = None
            paused_until = t + overhead
        committed = walking_to is not None or (commit and paused_until is not None and t < paused_until)
        if not committed and target is not None and (target.id in collected or t > target.expires):
            wasted += leg
            leg = 0.0
            target = None
            replan = True
        if not committed and (replan or target is None):
            latest_scan = replan_times[replan_index - 1] if replan_index else None
            candidates = [
                Candidate(tr.name, tr.class_id, tr.confidence, tr.x - x, tr.y - y, age=t - tr.first, track=tr)
                for tr in tracks
                if tr.id not in collected and tr.first <= t <= tr.expires and math.hypot(tr.x - x, tr.y - y) <= params["view_radius"]
                and (not visible_only or latest_scan in tr.seen)
            ]
            chosen = picker.pick(candidates, (x, y)) if candidates else None
            new_target = chosen.track if chosen is not None else None
            if target is not None and new_target is not target:
                wasted += leg
                leg = 0.0
            if commit:
                walking_to = (new_target.x, new_target.y) if new_target is not None else None
            elif overhead and new_target is not None and new_target is not target:
                paused_until = t + overhead  # the macro stops and scans before each new move
            target = new_target

        if paused_until is not None and t < paused_until:
            here = _stations_here(stations, t, x, y, params["station_radius"])
            if here:
                station_s += step
                value += step * sum(station_value(values, name) for name in here)
            t += step
            continue

        in_target_station = walking_to is None and target is not None and target.station and math.hypot(target.x - x, target.y - y) <= params["station_radius"]
        if in_target_station:
            gx, gy = x, y  # standing in the chosen station
        elif walking_to is not None:
            gx, gy = walking_to
        elif target is not None:
            gx, gy = target.x, target.y
        elif math.hypot(x, y) > 1.0:
            gx, gy = 0.0, 0.0  # idle: drift back to the gather start like the macro's idle return
        else:
            gx, gy = x, y
            idle += step
        dx, dy = gx - x, gy - y
        dist = math.hypot(dx, dy)
        if dist > 1e-6:
            move = min(dist, speed * step)
            x += dx / dist * move
            y += dy / dist * move
            walked += move
            if target is not None:
                leg += move
        here = _stations_here(stations, t, x, y, params["station_radius"])
        if here:
            station_s += step
            value += step * sum(station_value(values, name) for name in here)
        for tr in tracks:
            if tr.station:
                continue
            if tr.id not in collected and tr.first <= t <= tr.expires and math.hypot(tr.x - x, tr.y - y) <= params["collect_radius"]:
                collected.add(tr.id)
                value += token_value(values, tr.name)
                if tr is target:
                    leg = 0.0
                    target = None
        t += step

    return {
        "policy": picker.name,
        "collected": len(collected),
        "value": value,
        "walked": walked,
        "wasted": wasted + leg,
        "idle_s": idle,
        "station_s": station_s,
        "speed": speed,
    }


def _same_target(a, b):
    if not isinstance(a, dict) or not isinstance(b, dict):
        return a is None and b is None
    box_a = [round(v, 2) for v in a.get("box") or []]
    box_b = [round(v, 2) for v in b.get("box") or []]
    return a.get("name") == b.get("name") and box_a == box_b


def decision_replay(session, picker):
    runtime = geometry.recorded_runtime(session.meta)
    agree = total = 0
    picks = {}
    for scan in session.scans:
        detections = scan.get("detections") or []
        if not detections:
            continue
        chosen = picker.pick_recorded(runtime, detections, tuple(scan.get("pos") or (0.0, 0.0)))
        total += 1
        if _same_target(chosen, scan.get("target")):
            agree += 1
        name = chosen.get("name") if isinstance(chosen, dict) else None
        picks[name] = picks.get(name, 0) + 1
    return {"policy": picker.name, "scans": total, "agree": agree, "picks": picks}
