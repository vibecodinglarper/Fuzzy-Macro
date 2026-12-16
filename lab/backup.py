"""Hourly snapshots of the code, unfinished work included.

  python backup.py run  --repo C:/path/to/repo      take a snapshot of every worktree that changed
  python backup.py list                             show the snapshots
  python backup.py restore <name> <new folder>      unpack one into a folder that doesn't exist yet

Snapshots live in one bare Git repository next to this script (or --store), so only changed files take space.
They include uncommitted and new files, plus the ignored ones in EXTRAS. They are never pushed anywhere.
Standard library only: the scheduled copy has to work while the repository itself is broken.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

PREFIX = "refs/snapshots/"
STAMP = "%Y%m%d-%H%M%S"
# Ignored by Git but small and not recreatable. Recordings and models are left out: they are gigabytes.
EXTRAS = ("settings/profiles", "settings/patterns", "paths/masks/takes")
KEEP_ALL, KEEP_DAILY = timedelta(days=3), timedelta(days=30)  # after that, one a week
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def git(cwd, *args, env=None, check=True):
    done = subprocess.run(["git", *map(str, args)], cwd=cwd, env={**os.environ, **(env or {})}, text=True,
                          encoding="utf-8", errors="replace", capture_output=True, creationflags=NO_WINDOW)
    if check and done.returncode:
        raise RuntimeError(f"git {' '.join(map(str, args))}: {done.stderr.strip()}")
    return done.stdout.strip()


def worktrees(repo):
    lines = git(repo, "worktree", "list", "--porcelain").splitlines()
    return [path for path in (Path(line[9:]) for line in lines if line.startswith("worktree ")) if path.is_dir()]


def snapshot_tree(tree):
    """The worktree as a Git tree object, through a throwaway index so the real one isn't touched."""
    with tempfile.TemporaryDirectory() as folder:
        index = Path(folder) / "index"
        real = Path(git(tree, "rev-parse", "--path-format=absolute", "--git-path", "index"))
        if real.is_file():
            shutil.copy2(real, index)  # keeps Git from hashing every unchanged file again
        env = {"GIT_INDEX_FILE": str(index)}
        git(tree, "add", "-A", env=env)
        extras = [extra for extra in EXTRAS if (tree / extra).is_dir() and any((tree / extra).iterdir())]
        if extras:
            git(tree, "add", "-f", "-A", "--", *extras, env=env)
        return git(tree, "write-tree", env=env)


def snapshots(store):
    """[(name, time, worktree)], oldest first."""
    if not (store / "HEAD").is_file():
        return []
    found = []
    for ref in git(store, "for-each-ref", "--format=%(refname)", PREFIX).splitlines():
        name = ref[len(PREFIX):]
        tree, _, stamp = name.rpartition("/")
        found.append((name, datetime.strptime(stamp, STAMP), tree))
    return sorted(found, key=lambda item: item[1])


def expired(items, now):
    """Names to drop: everything is kept for 3 days, then the last one of each day, then of each week."""
    kept, drop = set(), []
    newest = {tree: name for name, _, tree in items}
    for name, when, tree in reversed(items):
        age = now - when
        if age <= KEEP_ALL or newest[tree] == name:
            continue
        slot = (tree, when.date()) if age <= KEEP_DAILY else (tree, when.isocalendar()[:2])
        if slot in kept:
            drop.append(name)
        kept.add(slot)
    return drop


def run(repo, store, now=None):
    now = now or datetime.now()
    if not (store / "HEAD").is_file():
        store.mkdir(parents=True, exist_ok=True)
        git(store, "init", "--bare", "-q")
    latest = {tree: name for name, _, tree in snapshots(store)}
    taken, failed = [], []
    for tree in worktrees(repo):
        try:
            content = snapshot_tree(tree)
            last = latest.get(tree.name)
            if last and git(store, "rev-parse", f"{PREFIX}{last}^{{tree}}") == content:
                continue
            head = git(tree, "rev-parse", "HEAD")
            who = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
                   for key, value in (("NAME", "backup"), ("EMAIL", "backup@localhost"))}
            commit = git(tree, "commit-tree", content, "-p", head, "-m", f"Snapshot of {tree.name}", env=who)
            name = f"{tree.name}/{now.strftime(STAMP)}"
            git(tree, "push", "-q", "--no-verify", store, f"{commit}:{PREFIX}{name}")
            taken.append(name)
        except (RuntimeError, OSError) as error:  # one broken worktree must not stop the others
            failed.append(f"{tree}: {error}")
    # Every branch as it is now too, so a deleted or rewritten branch can come back.
    git(repo, "push", "-q", "--no-verify", store, f"+refs/heads/*:{PREFIX.replace('snapshots', 'branches')}*", check=False)
    for name in expired(snapshots(store), now):
        git(store, "update-ref", "-d", PREFIX + name)
    git(store, "gc", "--auto", "-q", check=False)
    return taken, failed


def restore(store, name, target):
    if target.exists():
        raise SystemExit(f"{target} already exists. Choose a new folder: restoring never overwrites anything.")
    git(store, "rev-parse", "--verify", PREFIX + name)
    target.mkdir(parents=True)
    git(store, f"--work-tree={target}", "checkout", "-f", PREFIX + name, "--", ".",
        env={"GIT_INDEX_FILE": str(store / "restore-index")})
    (store / "restore-index").unlink(missing_ok=True)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--store", type=Path, default=Path(__file__).resolve().parent / "code.git")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run").add_argument("--repo", type=Path, required=True)
    commands.add_parser("list")
    back = commands.add_parser("restore")
    back.add_argument("name")
    back.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    if args.command == "run":
        taken, failed = run(args.repo, args.store)
        line = f"{time.strftime('%Y-%m-%d %H:%M')} saved {', '.join(taken) or 'nothing (no changes)'}"
        line += "".join(f"\n  FAILED {problem}" for problem in failed)
        with open(args.store.parent / "backup.log", "a", encoding="utf-8") as log:
            log.write(line + "\n")
        if sys.stdout:  # None under pythonw
            print(line)
        return 1 if failed else 0
    if args.command == "list":
        for name, when, _ in snapshots(args.store):
            print(f"{when:%a %d %b %H:%M}  {name}")
        return 0
    restore(args.store, args.name, args.folder.resolve())
    print(f"Restored {args.name} into {args.folder.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
