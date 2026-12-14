"""How far AI Gather walks really go, measured on recordings.

Mark Stations stay put, so after a walk toward one, the first scan that comes after the walk
shows where it really is from the player. For each such walk this prints the leftover offset,
split into along (still ahead > 0, overshot < 0) and across the walk, and the walk scale
    k = (planned - along) / commanded
which is what src/modules/misc/move_calibration.py learns live. k > 1 means walks go too far.

    python -m bench.replay.walks <session-or-folder>
"""
from __future__ import annotations

import argparse
import bisect
import math
import statistics

from bench.replay import geometry
from bench.replay.load import Session, find_sessions
from bench.replay.sim import is_station

MIN_WALK = 1.0        # tiles; shorter walks measure mostly noise
SCAN_DELAY_S = 0.05   # the frame must be taken this long after the keys came up
MAX_SCAN_WAIT_S = 1.5
MAX_MATCH = 4.0       # tiles from the expected leftover; further is another station
MAX_ACROSS = 1.0      # tiles sideways; further is another detection (same rule as move_calibration)
TARGET_AGE_S = 1.0    # the walk's target is the last one chosen at most this long before it


def _labels(meta):
    labels = (meta.get("runtime") or {}).get("token_labels") or {}
    return {int(k): v for k, v in labels.items()}


def station_walks(session, offset=None):
    """One dict per walk toward a Mark Station that a later scan measured."""
    meta = session.meta
    labels = _labels(meta)
    if offset is None:
        runtime = geometry.recorded_runtime(meta)
        offset = lambda box: geometry.box_offset(runtime, box)  # noqa: E731
    scans = session.scans
    targeted = [s for s in scans if s.get("target")]
    target_times = [s["t"] for s in targeted]
    frame_times = [s.get("frame_t") or s["t"] for s in scans]
    walks = []
    for move in session.moves:
        if not move.get("moved") or move.get("t0") is None or move.get("t1") is None:
            continue
        i = bisect.bisect_right(target_times, move["t0"]) - 1
        if i < 0 or move["t0"] - target_times[i] > TARGET_AGE_S:
            continue
        target = targeted[i]["target"]
        name = target.get("name")
        if not is_station(name):
            continue
        px, py = float(move.get("tx") or 0.0), float(move.get("ty") or 0.0)
        planned = math.hypot(px, py)
        if planned < MIN_WALK or math.hypot(float(target.get("tx", px)) - px, float(target.get("ty", py)) - py) > 0.05:
            continue  # a sweep step or a walk to somewhere near the station, not to it
        scale = float(move.get("scale") or 1.0)
        commanded = planned * scale
        j = bisect.bisect_left(frame_times, move["t1"] + SCAN_DELAY_S)
        if j >= len(scans) or frame_times[j] - move["t1"] > MAX_SCAN_WAIT_S:
            continue
        ux, uy = px / planned, py / planned
        best = None
        for det in scans[j].get("detections") or []:
            if labels.get(int(det.get("class_id", -1))) != name:
                continue
            lx, ly = offset(det["box"])
            # expected leftover if the walk went exactly as planned is (0, 0)
            d = math.hypot(lx, ly)
            if d <= MAX_MATCH and (best is None or d < best[0]):
                best = (d, lx, ly)
        if best is None:
            continue
        _, lx, ly = best
        along = lx * ux + ly * uy
        across = -lx * uy + ly * ux
        walks.append({
            "t": move["t0"], "name": name, "planned": planned, "scale": scale,
            "counted": abs(across) <= MAX_ACROSS,
            "leftover": math.hypot(lx, ly), "along": along, "across": across,
            "k": (planned - along) / commanded if commanded > 0 else None,
        })
    return walks


def report(session, walks):
    lines = [f"{session.path.name}: {len(walks)} measured station walks"]
    if not walks:
        return "\n".join(lines)
    lines.append("     t  station                 planned  scale  leftover   along  across      k")
    t0 = session.scans[0]["t"] if session.scans else 0.0
    for w in walks:
        lines.append(
            f"{w['t'] - t0:6.1f}  {w['name'][:22]:22}  {w['planned']:7.2f}  {w['scale']:5.2f}  "
            f"{w['leftover']:8.2f}  {w['along']:6.2f}  {w['across']:6.2f}  {w['k']:5.2f}{'' if w['counted'] else '  (sideways: left out)'}"
        )
    counted = [w for w in walks if w["counted"] and w["k"] is not None]
    if not counted:
        lines.append(f"  no walk ends within {MAX_ACROSS:g} tile sideways of its station; nothing to measure")
        return "\n".join(lines)
    lines.append(
        f"  median k {statistics.median(w['k'] for w in counted):.2f} over {len(counted)} walks, "
        f"median |across| {statistics.median(abs(w['across']) for w in counted):.2f} tiles"
        f" (k > 1: walks go too far; {len(walks) - len(counted)} left out as more than {MAX_ACROSS:g} tile sideways)"
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", help="a replay session folder, or a folder of them")
    args = parser.parse_args(argv)
    paths = find_sessions(args.path)
    if not paths:
        parser.error(f"no replay sessions in {args.path}")
    for path in paths:
        session = Session(path)
        print(report(session, station_walks(session)))


if __name__ == "__main__":
    main()
