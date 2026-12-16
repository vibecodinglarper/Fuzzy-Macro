"""python -m lab <command>, from the repository root with the macro's Python. See lab/README.md."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from lab import gathering, plans, runner, store as jobs, timing


def parse_items(pairs):
    """["gumdrops=10"] -> {"gumdrops": 10}"""
    items = {}
    for pair in pairs or ():
        name, _, count = pair.partition("=")
        if not name or not count.isdigit() or not int(count):
            raise ValueError(f"'{pair}' should look like gumdrops=10")
        items[name.replace("_", " ")] = int(count)
    return items


def gather(store, args):
    if args.action == "show":
        folders = [Path(args.folder)] if args.folder else gathering.sittings(store)[-1:]
        if not folders:
            print("No gathers have been played yet.")
            return 0
        print(f"{folders[0]}\n{gathering.summary(gathering.load(folders[0]))}")
        return 0
    items = None
    if args.action == "masks":
        blocks, items = plans.masks(), plans.MASK_ITEMS
    elif args.action == "check":
        blocks = plans.check(args.mins)
    else:
        if not args.switch:
            raise ValueError(f"say what to compare, e.g. --switch fast. There are {', '.join(plans.SWITCHES)}")
        if not (runner.ROOT / "paths" / "cannon_to_field" / f"{args.field}.py").is_file():
            raise ValueError(f"there is no field called {args.field}")
        blocks = plans.versus(args.field, args.switch, args.mins, args.pairs)
    if args.dry_run:
        print(plans.describe(blocks, items))
        return 0
    return gathering.run(store, args.checkout, args.action, blocks, items, args.hive, args.commit)


def add(store, args):
    commits = [runner.commit_id(name) for name in args.commit]
    tests = jobs.all_tests(runner.ROOT, [args.all]) if args.all else args.test
    if not tests:
        raise ValueError("name a test, or use --all field")
    allowed = parse_items(args.items)
    for test in tests:
        jobs.check_test(test, runner.ROOT, allowed)
    rounds = [min(args.batch, args.runs - done) for done in range(0, args.runs, args.batch)]
    batches = [(test, commit, number) for number in rounds for test in tests for commit in commits]
    # small batches in turn, so that lag or a buff hits every version alike
    shares = [jobs.share_items(test, runner.ROOT, number, allowed) if allowed else None for test, _, number in batches]
    for (test, commit, number), items in zip(batches, shares):
        store.add(test, commit, number, args.priority, args.note, items)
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
    new.add_argument("--items", nargs="+", metavar="ITEM=COUNT", help="what mask routes may use up in all, e.g. gumdrops=10; ask the player first")
    run = commands.add_parser("run", help="run the queue; takes over the keyboard and mouse")
    run.add_argument("--minutes", type=float)
    run.add_argument("--forever", action="store_true", help="wait for new jobs instead of ending")
    run.add_argument("--fill", metavar="COMMIT", help="with an empty queue, keep testing this commit's routes")
    run.add_argument("--hive", type=int, choices=range(1, 7), help="if it isn't the one in the settings")
    run.add_argument("--rejoin", action="store_true", help="after a disconnect, rejoin the private server and go on")
    run.add_argument("--checkout", type=Path, default=Path.home() / "fuzzy-macro-runner")
    field = commands.add_parser("gather", help="whole gathers with a setting off and on; takes over the keyboard and mouse")
    field.add_argument("action", choices=("check", "masks", "versus", "show"), help="show prints the last results again, offline")
    field.add_argument("folder", nargs="?", help="for show: another sitting's folder")
    field.add_argument("--switch", nargs="+", choices=plans.SWITCHES, help="for versus: what is on in every other gather")
    field.add_argument("--field", default="pine tree")
    field.add_argument("--mins", type=float, default=4, help="per gather; in check, the Pine Tree ones")
    field.add_argument("--pairs", type=int, default=3)
    field.add_argument("--hive", type=int, choices=range(1, 7), help="if it isn't the one in the settings")
    field.add_argument("--commit", default="HEAD")
    field.add_argument("--dry-run", action="store_true", help="only say what it would do and how long it takes")
    field.add_argument("--checkout", type=Path, default=Path.home() / "fuzzy-macro-runner")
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
            return runner.work(store, args.checkout, args.minutes, args.forever, args.hive, fill, rejoining=args.rejoin)
        if args.command == "gather":
            return gather(store, args)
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
