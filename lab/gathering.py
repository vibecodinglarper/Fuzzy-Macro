"""Starts a list of gathers (lab/plans.py) in the game and says in plain words what came out. No Claude needed."""
from __future__ import annotations

import json
import math
import statistics
import time
from pathlib import Path

from lab import plans, runner

BETTER, WORSE, UNCLEAR = "better", "worse", "no clear difference"
PAIRS_NEEDED = 3
MAX_AWAY = 0.05  # share of a gather that may be spent paused behind another window before it no longer counts
STUCK_SECONDS = 60  # longer than this without finding the sprinkler again, and the position can't be trusted


def measure(recording):
    """What one gather's recording shows, offline."""
    from bench.replay import sim
    from bench.replay.load import Session
    from bench.replay.profile import load_values

    session = Session(recording)
    scans = session.scans
    if len(scans) < 2:
        return None
    start, end = scans[0]["t"], scans[-1]["t"]
    minutes = max(end - start, 1.0) / 60
    found = sorted({(scan.get("anchor") or {}).get("time") or start for scan in scans})
    marks = [start, *(at for at in found if start < at < end), end]
    estimate = sim.recorded_estimate(session, sim.build_tracks(session), load_values("values_blue"))
    moves = [move for move in session.moves if move.get("moved")]
    return {
        "minutes": round(minutes, 2),
        "value_per_min": round(estimate["value"] / minutes, 1),
        "tokens_per_min": round(estimate["collected"] / minutes, 1),
        "no_target": round(sum(not scan.get("target") for scan in scans) / len(scans), 3),
        "longest_lost": round(max(b - a for a, b in zip(marks, marks[1:])), 1),
        "farthest": round(max(math.hypot(*(scan.get("pos") or (0, 0))) for scan in scans), 1),
        "moves_per_min": round(len(moves) / minutes, 1),
    }


def honey_per_hour(row):
    if not row.get("honey_before") or not row.get("honey_after") or row["honey_after"] < row["honey_before"] or not row["seconds"]:
        return None
    return (row["honey_after"] - row["honey_before"]) / row["seconds"] * 3600


def load(folder):
    """The rows of a finished sitting, measured. The measurements are kept, because they take a while."""
    folder, rows = Path(folder), []
    path = folder / "blocks.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else ():
        row = json.loads(line)
        row["honey_per_hour"] = honey_per_hour(row)
        row["measured"] = None
        if row.get("recording"):
            kept = folder / "recordings" / row["recording"] / "measured.json"
            if not kept.is_file():
                kept.write_text(json.dumps(measure(kept.parent)), encoding="utf-8")
            row["measured"] = json.loads(kept.read_text(encoding="utf-8"))
        rows.append(row)
    return rows


def usable(row):
    return bool(row["gathered"] and not row["stopped"] and row["measured"] and not disturbed(row))


def disturbed(row):
    return row.get("away", 0) > MAX_AWAY * row["seconds"]


def ratios(rows, label, value):
    """This label against the normal gathers of the same field: each one over the nearest normal one, used once."""
    out = []
    for field in sorted({row["field"] for row in rows if row["label"] == label}):
        here = [row for row in rows if row["field"] == field and usable(row) and value(row)]
        normal = [row for row in here if row["label"] == plans.NORMAL]
        for row in (row for row in here if row["label"] == label):
            if not normal:
                break
            against = min(normal, key=lambda other: abs(other["block"] - row["block"]))
            if len(normal) > 1:
                normal.remove(against)
            out.append(value(row) / value(against))
    return out


def verdict(values):
    """What the pairs say: every one of them has to agree, and there have to be enough."""
    if not values:
        return "nothing to compare"
    middle = statistics.median(values) - 1
    if len(values) < PAIRS_NEEDED:
        return f"{middle:+.0%} in {len(values)} pair{'s' if len(values) > 1 else ''}: too few to be sure ({PAIRS_NEEDED} needed)"
    word = BETTER if min(values) > 1 else WORSE if max(values) < 1 else UNCLEAR
    return f"{word}, {middle:+.0%} ({min(values) - 1:+.0%} to {max(values) - 1:+.0%} in {len(values)} pairs)"


def mask_problems(rows):
    """Where the mask switch didn't do what it should: one trip when the mask has to change, none when it's on."""
    problems, worn = [], None
    for row in rows:
        before = row["worn_before"] or worn
        name = f"gather {row['block']} ({row['field']}, wants {row['mask']})"
        expected = 0 if before == row["mask"] else 1
        if before is None and row["trips"] <= 1:
            expected = row["trips"]  # nobody can say
        if row["trips"] != expected:
            problems.append(f"{name}: {row['trips']} trips to a shop, expected {expected}")
        if row["worn_after"] and row["worn_after"] != row["mask"]:
            problems.append(f"{name}: the {row['worn_after']} mask is on afterwards")
        elif not row["worn_after"]:
            problems.append(f"{name}: couldn't read the mask afterwards; look at the picture")
        if not row["gathered"] and not row["stopped"]:
            problems.append(f"{name}: the gather never ran")
        worn = row["worn_after"] or worn
    return problems


def summary(rows):
    lines = [f"{'':3}{'field':13}{'setting':22}{'min':>5}{'value/min':>11}{'tokens/min':>12}{'no target':>11}{'lost for':>10}{'honey/h':>10}"]
    for row in rows:
        seen, honey = row["measured"] or {}, row["honey_per_hour"]
        dash = "-"
        lines.append(f"{row['block']:<3}{row['field']:13}{row['label'][:21]:22}{seen.get('minutes', dash):>5}{seen.get('value_per_min', dash):>11}"
                     f"{seen.get('tokens_per_min', dash):>12}{format(seen['no_target'], '.0%') if seen else dash:>11}"
                     f"{format(seen['longest_lost'], '.0f') + ' s' if seen else dash:>10}{format(honey / 1e9, '.1f') + 'B' if honey else dash:>10}"
                     + ("" if usable(row) else "   not counted: " + ("stopped" if row["stopped"] else "the gather never ran" if not row["gathered"] else "no recording" if not row["measured"] else f"{row['away']:.0f} s behind another window")))
    masks = [row for row in rows if row["mask"]]
    if masks:
        problems = mask_problems(masks)
        lines += ["", f"Mask switch: {'every gather went as it should' if not problems else 'problems'} ({len(masks)} gathers)", *(f"  - {item}" for item in problems)]
    used = {}
    for row in rows:
        for name, count in row.get("items", {}).items():
            used[name] = used.get(name, 0) + count
    if used:
        lines.append("Items used: " + ", ".join(f"{count} {name}" for name, count in used.items()))
    plain = [row for row in rows if not row["mask"]]
    if plain:
        lines.append("")
        lost = [row for row in plain if usable(row) and row["measured"]["longest_lost"] > STUCK_SECONDS]
        lines.append("Drift recovery: " + (f"the position was lost for over {STUCK_SECONDS} s in gather " + ", ".join(str(row["block"]) for row in lost)
                                           if lost else f"never lost for over {STUCK_SECONDS} s") + " (Blue Flower on 2026-12-15, with the old pattern: 245 s)")
        for label in dict.fromkeys(row["label"] for row in plain if row["label"] != plans.NORMAL):
            lines.append(f"{label} against normal, token value: {verdict(ratios(plain, label, lambda row: row['measured']['value_per_min']))}")
            lines.append(f"{'':{len(label)}}                 honey: {verdict(ratios(plain, label, lambda row: row['honey_per_hour']))}")
    return "\n".join(lines)


def sittings(store):
    return sorted((store.folder / "gathers").glob("*/"))


def run(store, checkout, name, blocks, items=None, hive=None, commit="HEAD", say=print):
    """Play the blocks in the lab's own checkout, then print the results."""
    if runner.macro_running():
        say("The macro is running. Stop it first.")
        return 1
    runner.prepare(checkout, runner.commit_id(commit))
    folder = store.folder / "gathers" / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    folder.mkdir(parents=True)
    plan = folder / "plan.json"
    plan.write_text(json.dumps({"name": name, "blocks": blocks, "items": items or {}, "hive": hive, "commit": runner.commit_id(commit)}, indent=1),
                    encoding="utf-8")
    say(f"{plans.describe(blocks, items)}\nF3 or switching windows stops it. Log: {folder / 'log.txt'}")
    # Twice the estimate: a miss costs a reset and another flight.
    code = runner.play(runner.GAME.with_name("gather_game.py"), [plan, folder], folder, checkout, runner.START_SECONDS + plans.minutes(blocks) * 120)
    why = {None: "It hung and was ended.", 0: "Finished.", runner.BUSY: "Another route tool is using Roblox.", runner.GAME_CLOSED: "Roblox is closed.",
           runner.HALTED: "Stopped: F3, another window, or the hive wasn't found."}.get(code, f"It ended early ({code}).")
    say(f"{why} The log's last lines:\n" + "\n".join((folder / "log.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-5:]))
    rows = load(folder)
    if rows:
        text = summary(rows)
        (folder / "summary.txt").write_text(text + "\n", encoding="utf-8")
        say("\n" + text)
    return 1 if code is None else code
