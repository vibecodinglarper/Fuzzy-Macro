"""The job queue and its results: plain JSON files in one folder, so a second PC can share it over the network.

  queue/    jobs waiting, taken in name order (priority, then time)
  running/  the job a runner has taken; moving the file there is what claims it
  done/     finished jobs
  results/<job>/attempts.jsonl, log.txt and pictures
"""
from __future__ import annotations

import itertools
import json
import math
import os
import re
import socket
import time
import uuid
from collections import Counter
from pathlib import Path

PASS, FAIL, SETUP, STOPPED = "pass", "fail", "setup", "stopped"
KINDS = ("field", "ramp", "between", "home", "fasthome", "collect", "quest", "mask", "reset")
# Their routes use up items, or the prompt at the end costs tickets.
NEVER = {"glue_dispenser", "buy_ant_pass", "honeystorm"}
GROUPS = {"field": "cannon_to_field", "ramp": "ramp_to_field", "between": "field_to_field", "quest": "quests", "home": "field_to_hive", "fasthome": "field_to_hive_fast", "collect": "collect", "mask": "masks"}


_added = itertools.count()  # keeps jobs added in the same second in order


def home():
    return Path(os.environ.get("FUZZY_LAB_HOME") or Path.home() / "fuzzy-macro-tests")


class Store:
    def __init__(self, folder=None):
        self.folder = Path(folder) if folder else home()
        for name in ("queue", "running", "done", "results"):
            (self.folder / name).mkdir(parents=True, exist_ok=True)

    def add(self, test, commit, runs=5, priority=5, note="", items=None):
        job = {"id": f"{priority}-{time.strftime('%Y%m%d-%H%M%S')}-{next(_added):04d}-{uuid.uuid4().hex[:4]}", "test": test, "commit": commit,
               "runs": runs, "note": note, **({"items": items} if items else {})}
        self._write(self.folder / "queue" / f"{job['id']}.json", job)
        return job

    @staticmethod
    def _write(path, job):
        part = path.with_suffix(".part")  # a runner must never read half a file
        part.write_text(json.dumps(job, indent=1), encoding="utf-8")
        os.replace(part, path)

    def waiting(self):
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted((self.folder / "queue").glob("*.json"))]

    def claim(self):
        for path in sorted((self.folder / "queue").glob("*.json")):
            target = self.folder / "running" / path.name
            try:
                os.rename(path, target)
            except OSError:  # another runner was first
                continue
            job = json.loads(target.read_text(encoding="utf-8"))
            job.update(machine=socket.gethostname(), started=time.time())
            self._write(target, job)
            return job
        return None

    def put_back(self, job):
        os.replace(self.folder / "running" / f"{job['id']}.json", self.folder / "queue" / f"{job['id']}.json")

    def finish(self, job, outcome):
        job = {**job, "outcome": outcome, "finished": time.time()}
        self._write(self.folder / "done" / f"{job['id']}.json", job)
        (self.folder / "running" / f"{job['id']}.json").unlink(missing_ok=True)

    def results_folder(self, job):
        folder = self.folder / "results" / job["id"]
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def attempts(self, job):
        path = self.folder / "results" / job["id"] / "attempts.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def finished(self):
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted((self.folder / "done").glob("*.json"))]


def uses_items(path):
    """Mask routes say ("use", item); other paths call the inventory. The game script refuses these as well."""
    text = path.read_text(encoding="utf-8")
    return "useItemInInventory" in text or "('use'," in text or '("use",' in text


def all_tests(root, kinds=KINDS):
    """Every test the routes in this checkout allow."""
    tests = []
    for kind in kinds:
        if kind == "reset":
            tests.append("reset")
            continue
        folder = Path(root) / "paths" / GROUPS[kind]
        for path in sorted(folder.rglob("*.py") if kind == "between" else folder.glob("*.py")):  # between:pine tree/rose
            if path.stem not in NEVER and not uses_items(path):
                tests.append(f"{kind}:{path.relative_to(folder).with_suffix('').as_posix()}")
    return tests


def item_uses(path):
    """{item: times one run uses it} for a recorded route."""
    return dict(Counter(re.findall(r"""\(['"]use['"],\s*['"]([^'"]+)['"]\)""", path.read_text(encoding="utf-8"))))


def share_items(test, root, runs, allowed):
    """What a batch of `runs` may use up, taken from the total in `allowed`. A ValueError when that isn't enough."""
    kind, _, name = test.partition(":")
    needed = {item: count * runs for item, count in item_uses(Path(root) / "paths" / GROUPS[kind] / f"{name}.py").items()}
    for item, count in needed.items():
        if allowed.get(item, 0) < count:
            raise ValueError(f"{test} needs {count} more {item}, and only {allowed.get(item, 0)} are left of the amount you allowed")
        allowed[item] -= count
    return needed


def check_test(test, root, items=None):
    """The test's name if it can run, else a ValueError saying why not. `items` are the amounts it may use up."""
    kind, _, name = test.partition(":")
    if kind not in KINDS:
        raise ValueError(f"unknown test '{test}': it starts with one of {', '.join(KINDS)}")
    if name in NEVER:
        raise ValueError(f"{name} is never tested: it uses up items or tickets")
    if kind != "reset":
        path = Path(root) / "paths" / GROUPS[kind] / f"{name}.py"
        if not path.is_file():
            raise ValueError(f"there is no paths/{GROUPS[kind]}/{name}.py")
        if uses_items(path) and not (items and kind == "mask"):
            raise ValueError(f"{name} uses items. Say how many it may use up, e.g. --items gumdrops=10" if kind == "mask" else
                             f"{name} is never tested: its route uses items")
    return test


def lower_bound(passes, runs, z=1.645):
    """The success rate we can be about 95% sure the route is above (Wilson)."""
    if not runs:
        return 0.0
    rate = passes / runs
    middle = rate + z * z / (2 * runs)
    spread = z * math.sqrt(rate * (1 - rate) / runs + z * z / (4 * runs * runs))
    return (middle - spread) / (1 + z * z / runs)


def median(values):
    values = sorted(values)
    return values[(len(values) - 1) // 2] if values else None


def summary(store):
    """{(test, commit): {...}} over finished jobs. Setup problems and stopped runs don't count against a route."""
    rows = {}
    for job in store.finished():
        row = rows.setdefault((job["test"], job["commit"]), {"passes": 0, "fails": 0, "setup": 0, "seconds": [], "failed_jobs": [], "last": 0})
        row["last"] = max(row["last"], job.get("finished", 0))
        for attempt in store.attempts(job):
            if attempt["outcome"] == PASS:
                row["passes"] += 1
                row["seconds"].append(attempt["seconds"])
            elif attempt["outcome"] == FAIL:
                row["fails"] += 1
                if job["id"] not in row["failed_jobs"]:
                    row["failed_jobs"].append(job["id"])
            elif attempt["outcome"] == SETUP:
                row["setup"] += 1
    for row in rows.values():
        runs = row["passes"] + row["fails"]
        row.update(runs=runs, sure=lower_bound(row["passes"], runs), median=median(row["seconds"]))
    return rows


def verdict(old, new):
    """Whether a candidate may replace what it was tested against."""
    if new["runs"] < 10 or old["runs"] < 10:
        return "not enough runs (10 each)"
    if new["passes"] / new["runs"] < old["passes"] / old["runs"] - 0.05:
        return "less reliable"
    if new["median"] is None or old["median"] is None:
        return "never passes"
    if new["median"] < old["median"] - 0.2:
        return f"better: {old['median'] - new['median']:.1f} s faster"
    if new["passes"] / new["runs"] > old["passes"] / old["runs"] + 0.05:
        return "better: more reliable"
    return "no real difference"
