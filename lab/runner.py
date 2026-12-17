"""Takes jobs from the queue, checks out the commit each one names, and runs it in the game. No Claude needed."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from lab import store as jobs

ROOT = Path(__file__).resolve().parents[1]
GAME = Path(__file__).resolve().with_name("game.py")
GAME_ITEMS = GAME.with_name("game_items.py")
REJOIN = GAME.with_name("rejoin.py")
REJOIN_SECONDS, REJOINS = 900, 3  # for one; and how many in a row may end without a single attempt
START_SECONDS, ATTEMPT_SECONDS = 180, 240  # loading the text reader; one attempt with every retry the macro makes
BUSY, GAME_CLOSED, HALTED = 3, 4, 5
RELEASE_KEYS = ("import sys; sys.path.insert(0, '.'); from modules.controls.keyboard import keyboard; "
                "keyboard.releaseMovement(); [keyboard.keyUp(k, False) for k in ('e', ',', '.', 'shift')]")


def git(*args, cwd=ROOT, check=True):
    done = subprocess.run(["git", *map(str, args)], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        raise RuntimeError(f"git {' '.join(map(str, args))}: {done.stderr.strip()}")
    return done.stdout.strip()


def main_checkout():
    """The folder the macro is really used from, whose settings the tests copy."""
    return Path(git("worktree", "list", "--porcelain").splitlines()[0][9:])


def commit_id(name):
    return git("rev-parse", "--verify", f"{name}^{{commit}}")


def copy_user_data(source, target):
    """The profile and small state files fresh for each job; the models once. Tests write to the copy only."""
    shutil.copytree(source / "settings/profiles", target / "settings/profiles", dirs_exist_ok=True)
    for folder in ("src/data/user", "src/data/models"):
        (target / folder).mkdir(parents=True, exist_ok=True)
    for path in (source / "src/data/user").iterdir():
        if path.is_file():
            shutil.copy2(path, target / "src/data/user" / path.name)
    for path in (source / "src/data/models").rglob("*"):
        copy = target / "src/data/models" / path.relative_to(source / "src/data/models")
        if path.is_file() and not (copy.is_file() and copy.stat().st_size == path.stat().st_size):
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)


def prepare(checkout, commit):
    """The runner's own worktree, at this commit."""
    if git("cat-file", "-t", commit, check=False) != "commit":
        git("fetch", "-q", "origin")  # queued on another PC
    if not (checkout / ".git").exists():
        git("worktree", "add", "--detach", checkout, commit)
    git("checkout", "-q", "--force", "--detach", commit, cwd=checkout)
    # The macro plays its patterns from this copy, which would otherwise stay at an earlier job's version.
    shutil.copytree(checkout / "settings/defaults/patterns", checkout / "settings/patterns", dirs_exist_ok=True)
    copy_user_data(main_checkout(), checkout)


def macro_running():
    """The macro itself would fight the test for the keyboard. Its window may be open, as long as it is stopped: then its
    only helper process is the one that shares its state, and playing adds another."""
    import psutil

    for process in psutil.process_iter(["name", "cmdline"]):
        if "python" in (process.info["name"] or "").lower() and any(Path(part).name == "main.py" for part in process.info["cmdline"] or ()):
            try:
                helpers = [child for child in process.children() if any("spawn_main" in part for part in child.cmdline())]
            except psutil.Error:
                return True
            if len(helpers) > 1:
                return True
    return False


def run_job(store, job, checkout, hive=None):
    """The exit code of lab/game.py, or None if it hung and was ended."""
    folder = store.results_folder(job)
    (folder / "job.json").write_text(json.dumps({**job, "hive": hive}), encoding="utf-8")
    try:
        return play(GAME_ITEMS if job.get("items") else GAME, [folder / "job.json", folder], folder, checkout,
                    START_SECONDS + job["runs"] * ATTEMPT_SECONDS * 2)  # disturbed attempts are played again
    except KeyboardInterrupt:
        store.put_back(job)
        raise


def play(script, args, folder, checkout, seconds):
    """Run one of the lab's game scripts in the checkout. Its exit code, or None if it took too long and was ended."""
    with open(folder / "log.txt", "a", encoding="utf-8") as log:
        game = subprocess.Popen([sys.executable, "-u", str(script), *map(str, args)], cwd=checkout / "src", stdout=log, stderr=subprocess.STDOUT)
        try:
            return game.wait(seconds)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(game.pid)] if sys.platform == "win32" else ["kill", "-9", str(game.pid)],
                           capture_output=True)
            game.wait()
            # A key that was down stays down after its process is gone.
            subprocess.run([sys.executable, "-c", RELEASE_KEYS], cwd=checkout / "src", capture_output=True)
            if isinstance(error, KeyboardInterrupt):
                raise
            return None


def rejoin(store, checkout, if_disconnected=False):
    """What lab/rejoin.py found: {"rejoined": bool, "why": ..., "hive": ...}."""
    folder = store.folder / "results" / f"rejoin-{time.strftime('%Y%m%d-%H%M%S')}"
    folder.mkdir(parents=True, exist_ok=True)
    result = folder / "result.json"
    play(REJOIN, [result, *(["--if-disconnected"] if if_disconnected else [])], folder, checkout, REJOIN_SECONDS)
    return json.loads(result.read_text(encoding="utf-8")) if result.is_file() else {"rejoined": False, "why": f"it crashed, see {folder}"}


def least_tested(store, commit, kinds):
    """Something useful to do with an empty queue: the test of this commit with the fewest runs."""
    rows = jobs.summary(store)
    tests = jobs.all_tests(ROOT, kinds)
    return min(tests, key=lambda test: sum(rows.get((test, commit), {}).get(part, 0) for part in ("runs", "setup")))


def work(store, checkout, minutes=None, forever=False, hive=None, fill=None, say=print, rejoining=False):
    """Runs jobs until the queue is empty, the time is up or someone takes the PC back."""
    rejoins = 0
    end = time.time() + minutes * 60 if minutes else None
    while end is None or time.time() < end:
        if macro_running():
            say("The macro is running. Stop it first.")
            return 1
        job = store.claim()
        if job is None and fill:
            store.add(least_tested(store, fill, ("field", "home", "fasthome", "collect")), fill, runs=3, priority=9, note="idle time")
            continue
        if job is None:
            if not forever:
                say("The queue is empty.")
                return 0
            time.sleep(10)
            continue
        say(f"{time.strftime('%H:%M')} {job['test']} at {job['commit'][:8]}, {job['runs']} runs")
        try:
            prepare(checkout, job["commit"])
        except (RuntimeError, OSError) as error:
            say(f"  can't check that out: {error}")
            store.finish(job, "no checkout")
            continue
        tried = len(store.attempts(job))
        code = run_job(store, job, checkout, hive)
        new = store.attempts(job)[tried:]
        if any(row["outcome"] in (jobs.PASS, jobs.FAIL) for row in new):
            rejoins = 0
        # A disconnected Roblox stays open, and then no route gets its turn.
        lost = code == GAME_CLOSED or (code == 0 and new and all(row["outcome"] == jobs.SETUP for row in new))
        if rejoining and lost and rejoins < REJOINS:
            answer = rejoin(store, checkout, if_disconnected=code == 0)
            if answer.get("stopped"):
                code = HALTED
            elif answer["rejoined"]:
                rejoins, hive = rejoins + 1, answer.get("hive") or hive
                store.put_back(job)
                say(f"  disconnected; rejoined at hive {hive}. The job starts over.")
                continue
            elif code == GAME_CLOSED:
                say(f"  couldn't rejoin: {answer['why']}")
        if code in (BUSY, GAME_CLOSED, HALTED):
            why = {BUSY: "another route tool is using Roblox", GAME_CLOSED: "Roblox is closed", HALTED: "stopped with F3, or another window kept the front"}[code]
            store.put_back(job)
            say(f"  {why}. The job is back in the queue.")
            return code
        store.finish(job, {0: "finished", None: "hung"}.get(code, f"crashed ({code})"))
        tries = store.attempts(job)
        say(f"  {sum(row['outcome'] == jobs.PASS for row in tries)} of {len(tries)} passed")
    say("Time is up.")
    return 0
