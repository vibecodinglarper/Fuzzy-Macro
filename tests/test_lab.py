"""The route lab: timing, queue, results, runner, in-game attempts (with a fake game) and backups."""
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from lab import backup, game, runner, store as jobs, timing

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def store(tmp_path):
    return jobs.Store(tmp_path / "lab")


def record(store, test, commit, outcomes, seconds=10.0):
    store.add(test, commit, len(outcomes))
    job = store.claim()
    with open(store.results_folder(job) / "attempts.jsonl", "w", encoding="utf-8") as file:
        for outcome in outcomes:
            file.write(json.dumps({"outcome": outcome, "seconds": seconds}) + "\n")
    store.finish(job, "finished")


# --- timing

def route(tmp_path, text):
    (tmp_path / "paths").mkdir(exist_ok=True)
    (tmp_path / "paths" / "r.py").write_text(text, encoding="utf-8")
    return timing.trace_route("r", tmp_path)


def test_seconds_are_split_by_what_they_are_spent_on(tmp_path):
    trace = route(tmp_path, 'self.keyboard.press(".")\nself.keyboard.slowPress("e")\nself.keyboard.walk("w", 2)\n'
                            'sleep(1)\nself.keyboard.keyDown("w", False)\ntime.sleep(3)\nself.keyboard.keyUp("w", False)\n')
    total = trace.totals()
    assert (total["turn"], total["walk"], total["still"], total["moving"]) == pytest.approx((0.02, 2, 1, 3))
    assert timing.lead_in(trace) == pytest.approx(0.02)


def test_a_route_that_waits_on_the_clock_still_ends(tmp_path):
    assert route(tmp_path, "start = time.time()\nwhile time.time() - start < 5: pass\n").now < 10
    assert route(tmp_path, "while True: sleep(1)\n").steps[-1][0] == "note"


def test_every_cannon_route_can_be_traced():
    failed = {name: error for name, trace, error in timing.report() if trace is None}
    assert set(failed) <= {"collect/glue_dispenser"}  # reads the inventory


# --- queue and results

def test_jobs_come_out_by_priority_and_only_once(store):
    store.add("field:rose", "a", priority=5)
    store.add("field:stump", "a", priority=1)
    assert [store.claim()["test"], store.claim()["test"], store.claim()] == ["field:stump", "field:rose", None]


def test_jobs_added_together_keep_their_order(store):
    commits = list("abababab")
    for commit in commits:
        store.add("field:rose", commit)
    assert [job["commit"] for job in store.waiting()] == commits


def test_a_job_put_back_can_be_claimed_again(store):
    store.add("reset", "a")
    store.put_back(store.claim())
    assert store.claim()["test"] == "reset"


@pytest.mark.parametrize("test", ["collect:glue_dispenser", "collect:buy_ant_pass", "field:nowhere", "shop:demon"])
def test_costly_or_unknown_tests_are_refused(test):
    with pytest.raises(ValueError):
        jobs.check_test(test, ROOT)
    assert test not in jobs.all_tests(ROOT)


@pytest.mark.parametrize("test", ["between:pine tree/rose", "quest:polar bear", "ramp:mushroom"])
def test_the_other_kinds_of_route_can_be_tested(test):
    assert jobs.check_test(test, ROOT) == test
    assert test in jobs.all_tests(ROOT)


def test_setup_problems_do_not_count_against_a_route(store):
    record(store, "field:rose", "a", ["pass", "setup", "fail", "stopped"])
    row = jobs.summary(store)["field:rose", "a"]
    assert (row["passes"], row["runs"], row["setup"]) == (1, 2, 1)


def test_few_runs_never_look_certain():
    assert jobs.lower_bound(3, 3) < 0.6 < 0.9 < jobs.lower_bound(50, 50)
    assert jobs.lower_bound(0, 0) == 0


@pytest.mark.parametrize("new, words", [
    ({"passes": 10, "runs": 10, "median": 8.0}, "better: 2.0 s faster"),
    ({"passes": 7, "runs": 10, "median": 5.0}, "less reliable"),
    ({"passes": 3, "runs": 3, "median": 5.0}, "not enough runs (10 each)"),
    ({"passes": 10, "runs": 10, "median": 9.9}, "no real difference"),
])
def test_a_faster_route_must_not_be_less_reliable(new, words):
    assert jobs.verdict({"passes": 10, "runs": 10, "median": 10.0}, new) == words


# --- runner

@pytest.fixture
def stub(monkeypatch, tmp_path):
    """The runner with a stand-in for the game: the script's text decides what a job does."""
    def install(script):
        (tmp_path / "game.py").write_text(script, encoding="utf-8")
    (tmp_path / "checkout" / "src").mkdir(parents=True)
    monkeypatch.setattr(runner, "GAME", tmp_path / "game.py")
    monkeypatch.setattr(runner, "prepare", lambda checkout, commit: None)
    monkeypatch.setattr(runner, "macro_running", lambda: False)
    return install


def run(store, tmp_path, **options):
    said = []
    return runner.work(store, tmp_path / "checkout", say=said.append, **options), said


WRITES_PASS = "import json, sys\nopen(sys.argv[2] + '/attempts.jsonl', 'a').write(json.dumps({'outcome': 'pass', 'seconds': 4}) + '\\n')\n"


def test_the_queue_is_worked_through(store, stub, tmp_path):
    stub(WRITES_PASS)
    store.add("field:rose", "a" * 40)
    store.add("field:stump", "a" * 40)
    code, _ = run(store, tmp_path)
    assert code == 0 and not store.waiting()
    assert {row["passes"] for row in jobs.summary(store).values()} == {1}


@pytest.mark.parametrize("code", [runner.BUSY, runner.GAME_CLOSED, runner.HALTED])
def test_taking_the_pc_back_stops_everything_and_keeps_the_job(store, stub, tmp_path, code):
    stub(f"raise SystemExit({code})")
    store.add("field:rose", "a" * 40)
    store.add("field:stump", "a" * 40)
    assert run(store, tmp_path)[0] == code
    assert len(store.waiting()) == 2 and not store.finished()


def test_a_hung_game_is_ended_and_its_keys_released(store, stub, tmp_path, monkeypatch):
    stub("import time\ntime.sleep(60)")
    monkeypatch.setattr(runner, "START_SECONDS", 1)
    monkeypatch.setattr(runner, "ATTEMPT_SECONDS", 0)
    marker = tmp_path / "released"
    monkeypatch.setattr(runner, "RELEASE_KEYS", f"open({str(marker)!r}, 'w').close()")
    store.add("field:rose", "a" * 40)
    assert run(store, tmp_path)[0] == 0
    assert store.finished()[0]["outcome"] == "hung" and marker.exists()


def test_the_running_macro_blocks_the_queue(store, stub, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "macro_running", lambda: True)
    store.add("field:rose", "a" * 40)
    assert run(store, tmp_path)[0] == 1 and len(store.waiting()) == 1


def test_exit_codes_match_the_game_script():
    assert (runner.BUSY, runner.GAME_CLOSED, runner.HALTED) == (game.BUSY, game.GAME_CLOSED, game.HALTED)
    assert (jobs.PASS, jobs.FAIL, jobs.SETUP, jobs.STOPPED) == (game.PASS, game.FAIL, game.SETUP, game.STOPPED)


@pytest.mark.parametrize("helpers, running", [(1, False), (2, True)])
def test_a_stopped_macro_may_stay_open(helpers, running, monkeypatch):
    import psutil

    child = SimpleNamespace(cmdline=lambda: ["python", "-c", "from multiprocessing.spawn import spawn_main; spawn_main()"])
    macro = SimpleNamespace(info={"name": "python.exe", "cmdline": ["python", "main.py"]}, children=lambda: [child] * helpers)
    monkeypatch.setattr(psutil, "process_iter", lambda _: [macro])
    assert runner.macro_running() is running


# --- one attempt in the game

class FakeMacro:
    def __init__(self, at_cannon=True, landed=True, prompt=""):
        self.setdat, self.location, self.calls, self.prompt = {}, "", [], prompt
        self.at_cannon, self.landed = at_cannon, landed
        self.keyboard = SimpleNamespace(releaseMovement=lambda: None, keyDown=self.key, keyUp=self.key, walk=self.key, press=self.key)

    def key(self, key, *_):
        self.calls.append(key)

    def reset(self, convert=True):
        assert convert is False
        return True

    def travelToField(self, field, context):
        return self.at_cannon

    def goToField(self, field):
        self.calls.append(f"go {field}")

    def runPath(self, name):
        self.calls.append(name)

    def placeSprinkler(self):
        return self.landed

    def faceDirection(self, field, way):
        self.calls.append(way)

    def isBesideEImage(self, name):
        return self.prompt == name

    def isBesideE(self, words):
        return self.prompt if any(word in self.prompt for word in words) else False

    def getTextBesideE(self):
        return self.prompt


def attempt(test, monkeypatch, tmp_path, running=1, **macro):
    monkeypatch.setattr(game.time, "sleep", lambda _: None)
    session = SimpleNamespace(macro=FakeMacro(**macro), run=SimpleNamespace(value=running), picture=lambda name: None, pictures=None)
    return game.Attempts(session, tmp_path, test).run(1), session.macro


@pytest.mark.parametrize("macro, outcome", [({}, "pass"), ({"landed": False}, "fail"), ({"at_cannon": False}, "setup")])
def test_field_outcomes(macro, outcome, monkeypatch, tmp_path):
    assert attempt("field:rose", monkeypatch, tmp_path, **macro)[0]["outcome"] == outcome


def test_the_way_home_is_only_judged_after_landing(monkeypatch, tmp_path):
    row, macro = attempt("fasthome:rose", monkeypatch, tmp_path, prompt="makehoney")
    assert row["outcome"] == "pass" and "field_to_hive_fast/rose" in macro.calls
    row, macro = attempt("home:rose", monkeypatch, tmp_path, landed=False)
    assert row["outcome"] == "setup" and "field_to_hive/rose" not in macro.calls


def test_a_collect_is_reached_but_never_used(monkeypatch, tmp_path):
    row, macro = attempt("collect:wealth_clock", monkeypatch, tmp_path, prompt="use the wealth clock")
    assert row["outcome"] == "pass" and "e" not in macro.calls
    row, macro = attempt("collect:wealth_clock", monkeypatch, tmp_path)
    assert row["outcome"] == "fail" and macro.calls.count("w") == 6 and "e" not in macro.calls


def test_a_misread_shop_prompt_is_read_again(monkeypatch, tmp_path):
    for reads, outcome in ((["adsnoiiodd", "eopen snop"], "pass"), ([""] * 9, "fail")):
        monkeypatch.setattr(FakeMacro, "getTextBesideE", lambda self, reads=reads: reads.pop(0))
        monkeypatch.setattr(game.Attempts, "ready", lambda *_: None)
        session = SimpleNamespace(macro=FakeMacro(), run=SimpleNamespace(value=1), picture=lambda name: None, to_start=lambda _: True)
        assert game.Attempts(session, tmp_path, "mask:diamond").run(1)["outcome"] == outcome


def test_items_are_never_used(monkeypatch, tmp_path):
    monkeypatch.setattr(FakeMacro, "runPath", lambda self, name: self.useItemInInventory("jelly beans"))
    row, _ = attempt("collect:wealth_clock", monkeypatch, tmp_path, prompt="use the wealth clock")
    assert row["outcome"] == "setup" and "item" in row["seen"]
    (tmp_path / "paths" / "masks").mkdir(parents=True)
    (tmp_path / "paths" / "masks" / "gummy.py").write_text("self.playRoute([\n    ('use', 'gumdrops'),\n])", encoding="utf-8")
    assert jobs.all_tests(tmp_path, ["mask"]) == []
    with pytest.raises(ValueError):
        jobs.check_test("mask:gummy", tmp_path)


def test_a_stopped_attempt_is_not_a_result(monkeypatch, tmp_path):
    assert attempt("field:rose", monkeypatch, tmp_path, running=0)[0]["outcome"] == "stopped"


# --- backups

@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "repo"
    folder.mkdir()
    backup.git(folder, "init", "-q")
    (folder / ".gitignore").write_text("settings/profiles\nbig.bin\n", encoding="utf-8")
    (folder / "code.py").write_text("one\n", encoding="utf-8")
    backup.git(folder, "add", "-A")
    backup.git(folder, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "first")
    return folder


def test_a_snapshot_has_unfinished_work_and_leaves_the_repo_alone(repo, tmp_path):
    store, now = tmp_path / "backups" / "code.git", datetime(2026, 12, 16, 12)
    (repo / "code.py").write_text("two\n", encoding="utf-8")
    (repo / "new.py").write_text("new\n", encoding="utf-8")
    (repo / "big.bin").write_text("ignored", encoding="utf-8")
    (repo / "settings" / "profiles").mkdir(parents=True)
    (repo / "settings" / "profiles" / "p.txt").write_text("mine", encoding="utf-8")
    before = backup.git(repo, "status", "--porcelain")
    taken, failed = backup.run(repo, store, now)
    assert len(taken) == 1 and not failed
    assert backup.git(repo, "status", "--porcelain") == before
    backup.restore(store, taken[0], tmp_path / "back")
    found = {path.relative_to(tmp_path / "back").as_posix() for path in (tmp_path / "back").rglob("*") if path.is_file()}
    assert found == {".gitignore", "code.py", "new.py", "settings/profiles/p.txt"}
    assert (tmp_path / "back" / "code.py").read_text(encoding="utf-8") == "two\n"
    with pytest.raises(SystemExit):
        backup.restore(store, taken[0], tmp_path / "back")


def test_nothing_is_saved_without_changes(repo, tmp_path):
    store, now = tmp_path / "backups" / "code.git", datetime(2026, 12, 16, 12)
    assert backup.run(repo, store, now)[0] and not backup.run(repo, store, now + timedelta(hours=1))[0]


def test_old_snapshots_thin_out_but_the_newest_stays():
    now = datetime(2026, 12, 16, 12)
    items = [(f"r/{hours}", now - timedelta(hours=hours), "r") for hours in range(24 * 60, 0, -1)]
    gone = set(backup.expired(items, now))
    left = [when for name, when, _ in items if name not in gone]
    assert sum(now - when <= timedelta(days=3) for when in left) == 72
    assert 100 < len(left) < 110
    assert backup.expired([("r/old", now - timedelta(days=400), "r")], now) == []


def test_the_backup_script_runs_on_its_own(repo, tmp_path):
    script = tmp_path / "b" / "backup.py"
    script.parent.mkdir()
    script.write_bytes((ROOT / "lab" / "backup.py").read_bytes())
    done = subprocess.run([sys.executable, "-I", str(script), "run", "--repo", str(repo)], capture_output=True, text=True)
    assert done.returncode == 0 and "saved repo/" in done.stdout
