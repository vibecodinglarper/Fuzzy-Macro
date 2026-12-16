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


def _target_field(scan):
    """The scan's target as (name, field x, field y), or None."""
    target = scan.get("target")
    if not isinstance(target, dict) or target.get("tx") is None:
        return None
    px, py = scan.get("pos") or (0.0, 0.0)
    return (target.get("name"), px + target["tx"], py + target["ty"])


def _count_switches(scans, same_radius=0.9):
    """Times the target moved to a different token (not the same token seen from a new spot)."""
    switches = 0
    previous = None
    for scan in scans:
        current = _target_field(scan)
        if previous is not None and current is not None:
            if current[0] != previous[0] or math.hypot(current[1] - previous[1], current[2] - previous[2]) > same_radius:
                switches += 1
        if current is not None:
            previous = current
    return switches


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
    switches = _count_switches(scans)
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


def _fmt(value, digits=1):
    return "-" if value is None else f"{value:.{digits}f}"


def compare(sessions, pickers, values, sim_params=None):
    """Decision replay and simulated collection for each picker over each session."""
    from bench.replay import sim

    lines = []
    for session in sessions:
        tracks = sim.build_tracks(session, sim_params)
        rows = [sim.recorded_estimate(session, tracks, values, sim_params)]
        decisions = {}
        for picker in pickers:
            rows.append(sim.simulate(session, picker, values, tracks=tracks, params=sim_params))
            decisions[picker.name] = sim.decision_replay(session, picker)
        stations = sum(1 for tr in tracks if tr.station)
        lines.append(f"{session.path.name}: {len(tracks) - stations} token tracks, {stations} station tracks")
        lines.append(f"  {'policy':<16}{'value':>8}{'tokens':>8}{'station s':>10}{'walked':>9}{'wasted':>9}{'idle s':>8}{'same pick':>11}")
        for row in rows:
            dec = decisions.get(row["policy"])
            agree = f"{100.0 * dec['agree'] / dec['scans']:.0f}%" if dec and dec["scans"] else "-"
            lines.append(
                f"  {row['policy']:<16}{_fmt(row['value']):>8}{row['collected']:>8}{_fmt(row.get('station_s')):>10}{_fmt(row['walked']):>9}"
                f"{_fmt(row['wasted']):>9}{_fmt(row['idle_s']):>8}{agree:>11}"
            )
        speed = next((row.get("speed") for row in rows if row.get("speed")), None)
        fuzzy = next((row for row in rows if row["policy"] == "fuzzy"), None)
        if fuzzy and rows[0]["collected"]:
            bias = 100.0 * (fuzzy["collected"] / rows[0]["collected"] - 1.0)
            lines.append(f"  sim bias: Fuzzy's picker, simulated, collects {bias:+.0f}% vs the recorded run; compare policies with each other, not with the recording")
        lines.append(f"  (simulated speed {_fmt(speed)} tiles/s; value uses the value table; 'same pick' = picks matching the recorded target)")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", help="a replay session folder, or a folder of them")
    parser.add_argument("--profile", action="append", default=[], help="movement profile (path or name in bench/profiles); repeat to compare")
    parser.add_argument("--values", default="values_blue", help="value table for scoring runs (default: values_blue)")
    parser.add_argument("--whole-field", action="store_true", help="also run every picker with the 'whole field' setting on")
    parser.add_argument("--no-fuzzy", action="store_true", help="leave Fuzzy's own picker out of the comparison")
    parser.add_argument("--pattern", default=None, help="pattern file to take Fuzzy's picker from (default: settings/defaults/patterns/fuzzy_ai_gather.py)")
    parser.add_argument("--speed", type=float, default=None, help="simulated walk speed in tiles/s (default: measured)")
    parser.add_argument("--visible-only", action="store_true", help="sim: offer the picker only tracks seen in the latest real scan")
    parser.add_argument("--move-overhead", default=None, help="sim: pause at each new target, in seconds, or 'auto' to measure it from the recording")
    parser.add_argument("--commit-moves", action="store_true", help="sim: finish each walk, then stand still for --move-overhead (auto unless given), like the macro")
    args = parser.parse_args(argv)
    paths = find_sessions(args.path)
    if not paths:
        parser.error(f"no replay sessions in {args.path}")
    sessions = [Session(path) for path in paths]
    for session in sessions:
        print(summarise(session))
    if not args.profile and args.no_fuzzy:
        return
    if args.profile or not args.no_fuzzy:
        from bench.replay import pickers as pk
        from bench.replay.profile import load_profile, load_values

        values = load_values(args.values)
        sim_params = {}
        if args.speed:
            sim_params["speed_tiles_per_s"] = args.speed
        if args.visible_only:
            sim_params["visible_only"] = True
        if args.move_overhead:
            sim_params["move_overhead_s"] = args.move_overhead if args.move_overhead == "auto" else float(args.move_overhead)
        if args.commit_moves:
            sim_params["commit_moves"] = True
            sim_params.setdefault("move_overhead_s", "auto")
        sim_params = sim_params or None
        print()
        for session in sessions:
            chosen = []
            settings = session.meta.get("pattern")
            kwargs = {"pattern_path": args.pattern} if args.pattern else {}
            for changes in ({"WHOLE_FIELD": False}, {"WHOLE_FIELD": True}) if args.whole_field else ({},):
                if not args.no_fuzzy:
                    chosen.append(pk.FuzzyPicker(settings, **kwargs, **changes))
                chosen.extend(pk.ProfilePicker(load_profile(name), settings, **kwargs, **changes) for name in args.profile)
            print(compare([session], chosen, values, sim_params))


if __name__ == "__main__":
    main()
