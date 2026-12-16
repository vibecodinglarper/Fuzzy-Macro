"""python -m lab <command>, from the repository root with the macro's Python. See lab/README.md."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lab import runner, store as jobs, timing


def add(store, args):
    commits = [runner.commit_id(name) for name in args.commit]
    tests = jobs.all_tests(runner.ROOT, [args.all]) if args.all else args.test
    if not tests:
        raise ValueError("name a test, or use --all field")
    for test in tests:
        jobs.check_test(test, runner.ROOT)
    rounds = [min(args.batch, args.runs - done) for done in range(0, args.runs, args.batch)]
    for number in rounds:  # small batches in turn, so that lag or a buff hits every version alike
        for test in tests:
            for commit in commits:
                store.add(test, commit, number, args.priority, args.note)
    print(f"Added {len(rounds) * len(tests) * len(commits)} jobs. {len(store.waiting())} waiting in {store.folder}")


def report(store, args):
    rows = jobs.summary(store)
    if not rows:
        print("No results yet.")
        return
    print(f"{'test':34}{'commit':10}{'passed':>9}{'sure of':>9}{'median s':>10}{'setup':>7}")
    for (test, commit), row in sorted(rows.items(), key=lambda item: (item[1]["sure"], item[0])):
        if args.commit and not commit.startswith(runner.commit_id(args.commit)):
            continue
        print(f"{test:34}{commit[:8]:10}{row['passes']:5}/{row['runs']:<3}{row['sure']:8.0%}{row['median'] or 0:10.1f}{row['setup']:7}")
        for job in row["failed_jobs"][-2:]:
            print(f"    failed: {store.folder / 'results' / job}")


def compare(store, args):
    old, new = runner.commit_id(args.old), runner.commit_id(args.new)
    rows = jobs.summary(store)
    shared = sorted({test for test, commit in rows if commit == old} & {test for test, commit in rows if commit == new})
    if not shared:
        print("No test has results for both yet.")
    for test in shared:
        a, b = rows[test, old], rows[test, new]
        print(f"{test:34}{a['passes']}/{a['runs']} at {a['median'] or 0:.1f} s -> {b['passes']}/{b['runs']} at {b['median'] or 0:.1f} s   {jobs.verdict(a, b)}")


def main(argv):
    parser = argparse.ArgumentParser(prog="lab", description=__doc__)
    parser.add_argument("--home", type=Path, help="queue folder (default: FUZZY_LAB_HOME, else ~/fuzzy-macro-tests)")
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("add", help="queue a test, e.g. add \"field:pine tree\" --commit main my-branch --runs 10")
    new.add_argument("test", nargs="*")
    new.add_argument("--all", choices=[kind for kind in jobs.KINDS if kind != "reset"])
    new.add_argument("--commit", nargs="+", default=["HEAD"])
    new.add_argument("--runs", type=int, default=5)
    new.add_argument("--batch", type=int, default=5)
    new.add_argument("--priority", type=int, choices=range(10), default=5, help="0 runs first")
    new.add_argument("--note", default="")
    run = commands.add_parser("run", help="run the queue; takes over the keyboard and mouse")
    run.add_argument("--minutes", type=float)
    run.add_argument("--forever", action="store_true", help="wait for new jobs instead of ending")
    run.add_argument("--fill", metavar="COMMIT", help="with an empty queue, keep testing this commit's routes")
    run.add_argument("--hive", type=int, choices=range(1, 7), help="if it isn't the one in the settings")
    run.add_argument("--checkout", type=Path, default=Path.home() / "fuzzy-macro-runner")
    commands.add_parser("queue", help="what is waiting")
    commands.add_parser("report", help="success rates, worst first").add_argument("--commit")
    versus = commands.add_parser("compare", help="two commits on the tests both ran")
    versus.add_argument("old")
    versus.add_argument("new")
    commands.add_parser("timing", help="where each route's seconds go, offline").add_argument("route", nargs="?")
    args = parser.parse_args(argv)
    if args.command == "timing":
        return timing.main(args.route)
    store = jobs.Store(args.home)
    try:
        if args.command == "run":
            fill = runner.commit_id(args.fill) if args.fill else None
            return runner.work(store, args.checkout, args.minutes, args.forever, args.hive, fill)
        if args.command == "queue":
            for job in store.waiting():
                print(f"{job['test']:34}{job['commit'][:8]:10}{job['runs']} runs  {job['note']}")
        else:
            {"add": add, "report": report, "compare": compare}[args.command](store, args)
    except (ValueError, RuntimeError) as error:
        print(error)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
