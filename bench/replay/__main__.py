"""Summarise replay recordings: python -m bench.replay <session folder or folder of sessions>."""

from __future__ import annotations

import argparse
import math
import statistics
from collections import Counter

from bench.replay.load import Session, find_sessions


def _percentile(values, pct):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(math.ceil(pct / 100.0 * len(ordered))) - 1))
    return ordered[index]


def _target_key(target):
    if not isinstance(target, dict):
        return None
    return (target.get("name"), tuple(round(v, 1) for v in target.get("box") or []))


def summarise(session):
    scans = session.scans
    moves = session.moves
    walks = session.of_type("walk")
    end = session.of_type("end")
    meta = session.meta
    lines = [f"{session.path.name}"]
    lines.append(
        f"  recorded {meta.get('started_local')} on {meta.get('platform')} "
        f"commit {(meta.get('git_commit') or '?')[:8]} model {meta.get('runtime', {}).get('token_model_label')} "
        f"({meta.get('runtime', {}).get('token_model_kind')})"
    )
    if not scans:
        lines.append("  no scans")
        return "\n".join(lines)
    duration = max(scans[-1]["t"] - scans[0]["t"], 1e-6)
    frames = [scan for scan in scans if scan.get("frame")]
    inference = [scan["timing_ms"]["inference"] for scan in scans if isinstance(scan.get("timing_ms"), dict) and "inference" in scan["timing_ms"]]
    total = [scan["timing_ms"]["total"] for scan in scans if isinstance(scan.get("timing_ms"), dict) and "total" in scan["timing_ms"]]
    targets = [scan.get("target") for scan in scans]
    switches = sum(1 for a, b in zip(targets, targets[1:]) if _target_key(a) != _target_key(b))
    names = Counter(t.get("name") for t in targets if isinstance(t, dict))
    detections = sum(len(scan.get("detections") or []) for scan in scans)
    tiles = sum(math.hypot(m.get("tx") or 0.0, m.get("ty") or 0.0) for m in moves if m.get("moved"))
    lines.append(f"  {len(scans)} scans over {duration:.1f}s ({len(scans) / duration:.1f}/s), {detections / len(scans):.1f} detections per scan")
    lines.append(f"  {len(frames)} frames saved, {end[-1].get('dropped_frames', 0) if end else '?'} dropped{'' if end else ' (no end event: cut off)'}")
    if inference:
        lines.append(
            f"  inference ms: mean {statistics.mean(inference):.1f} p95 {_percentile(inference, 95):.1f}; "
            f"scan total ms: mean {statistics.mean(total):.1f}"
        )
    lines.append(f"  target set on {sum(1 for t in targets if t)} scans, changed {switches} times; top: " + ", ".join(f"{n} x{c}" for n, c in names.most_common(5)))
    lines.append(f"  {len(moves)} moves ({tiles:.1f} tiles), {len(walks)} interruptible walks")
    if session.bad_lines:
        lines.append(f"  {session.bad_lines} unreadable event lines skipped")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="a replay session folder, or a folder of them")
    args = parser.parse_args(argv)
    sessions = find_sessions(args.path)
    if not sessions:
        parser.error(f"no replay sessions in {args.path}")
    for path in sessions:
        print(summarise(Session(path)))


if __name__ == "__main__":
    main()
