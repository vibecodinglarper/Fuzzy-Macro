"""Whole gathers in the lab: the plans, playing them with a fake macro, item amounts, rejoining and reading the results."""
import inspect
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from bench.replay.synth import make_session
from lab import game, gathering, plans, runner, store as jobs

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "lab"))  # the in-game scripts start inside a checkout and import each other by file name
import game_items  # noqa: E402
import gather_game  # noqa: E402
import rejoin  # noqa: E402
import session as lab_session  # noqa: E402


# --- plans

def test_plans_only_set_what_the_macro_knows():
    from modules.misc import settings_defaults

    known = set()
    for value in vars(settings_defaults).values():
        for group in [value, *(value.values() if isinstance(value, dict) else ())]:
            known |= set(map(str, group)) if isinstance(group, dict) else set()
    assert set(gather_game.QUIET) | set(plans.SWITCHES.values()) | set(plans.GATHER) | set(plans.masks()[0]["settings"]) <= known


def test_pairs_take_turns_in_going_first():
    labels = [item["label"] for item in plans.versus("rose", ["fast"], pairs=3)]
    assert labels == ["normal", "fast", "fast", "normal", "normal", "fast"]


def test_the_mask_plan_needs_each_trip_and_ends_with_diamond():
    from modules.misc import mask_choice

    blocks = plans.masks()
    assert [item["mask"] for item in blocks] == ["diamond", "gummy", "gummy", "diamond"]
    for item in blocks:
        assert mask_choice.wanted_mask(item["settings"], item["field"], item["mins"]) == item["mask"]
    assert jobs.item_uses(ROOT / "paths" / "masks" / "gummy.py") == {"gumdrops": 1}
    assert plans.MASK_ITEMS == {"gumdrops": 2}


# --- items

def test_never_more_items_than_agreed(tmp_path):
    used = []
    use = lab_session.ItemBudget(lambda name, **_: used.append(name) or True, {"gumdrops": 2}, tmp_path)
    assert [use("gumdrops"), use("jelly beans"), use(x=3, y=4), use("gumdrops"), use("gumdrops")] == [True, False, False, True, False]
    again = lab_session.ItemBudget(lambda name, **_: used.append(name) or True, {"gumdrops": 2}, tmp_path)  # the job was put back
    assert not again("gumdrops") and used == ["gumdrops"] * 2


def test_items_are_shared_out_over_the_batches():
    allowed = {"gumdrops": 6}
    assert jobs.check_test("mask:gummy", ROOT, allowed) == "mask:gummy"
    assert jobs.share_items("mask:gummy", ROOT, 5, allowed) == {"gumdrops": 5}
    with pytest.raises(ValueError, match="4 more"):
        jobs.share_items("mask:gummy", ROOT, 4, allowed)
    with pytest.raises(ValueError):
        jobs.check_test("mask:gummy", ROOT)


def test_running_out_of_items_is_not_the_routes_fault(tmp_path, monkeypatch):
    (tmp_path / "job.json").write_text(json.dumps({"items": {"gumdrops": 1}}), encoding="utf-8")
    macro = SimpleNamespace(setdat={}, useItemInInventory=lambda name, **_: True, keyboard=SimpleNamespace(releaseMovement=lambda: None),
                            getTextBesideE=lambda: "open shop" if macro.ok else "")
    macro.runPath = lambda name: setattr(macro, "ok", macro.useItemInInventory("gumdrops"))
    session = SimpleNamespace(macro=macro, run=SimpleNamespace(value=2), to_start=lambda _mask: True, picture=lambda name: None)
    attempts = game_items.BudgetAttempts(session, tmp_path, "mask:gummy")
    first, second = attempts.run(1), attempts.run(2)
    assert (first["outcome"], first["items"]) == (game_items.game.PASS, {"gumdrops": 1})
    assert (second["outcome"], second["items"]) == (game_items.game.SETUP, {}) and "used up" in second["seen"]


# --- playing a plan

class FakeMacro:
    """Gathers like the real one as far as the lab can tell: log messages, stopWhen, a mask trip when the mask is wrong."""

    def __init__(self, replays):
        self.setdat, self.replays = {"hive_number": 1, "ai_gather_fast_moves": True, "wreath": True}, replays
        self.worn, self.bag, self.seen, self.starts = "gummy", 10**9, [], True
        self.logger = SimpleNamespace(webhook=lambda *args, **kwargs: None)
        self.keyboard = SimpleNamespace(releaseMovement=lambda: None)
        self.useItemInInventory = lambda name, **_: True

    def _applySettingsState(self):
        pass

    def reset(self, convert=True):
        return True

    def getHoney(self):
        return self.bag

    def runPath(self, name):
        self.worn = name.split("/")[1]
        if self.worn == "gummy":
            assert self.useItemInInventory("gumdrops")

    def gather(self, field, settingsOverride, stopWhen=None):
        if not self.starts:
            return
        wanted = {"pine tree": "diamond", "clover": "gummy"}.get(field)
        if self.setdat["mask_auto_equip"] and wanted != self.worn:
            self.runPath(f"masks/{wanted}")
        assert not (stopWhen and stopWhen())  # the real gather gives up before travelling when it's already time to stop
        self.logger.webhook(f"Gathering: {field.title()}", "Limit")
        self.seen.append({name: self.setdat[name] for name in ("ai_gather_fast_moves", "ai_gather_whole_field", "wreath")})
        (self.replays / f"{len(self.seen)}").mkdir(parents=True)
        self.logger.webhook("Gathering: Ended", "Time Limit: 4m")
        self.bag += 10**6


@pytest.fixture
def playing(tmp_path, monkeypatch):
    from modules.misc import replay_log, worn_mask

    monkeypatch.setattr(replay_log, "replays_dir", lambda: tmp_path / "replays")
    monkeypatch.setattr(worn_mask, "look", lambda macro: macro.worn)
    monkeypatch.setattr(gather_game.time, "sleep", lambda _: None)
    macro = FakeMacro(tmp_path / "replays")
    session = SimpleNamespace(macro=macro, run=SimpleNamespace(value=2), picture=lambda name: None, apps=SimpleNamespace(robloxWindowGone=lambda: False))

    def play(blocks, items=None):
        code = gather_game.play(session, {"blocks": blocks, "items": items}, tmp_path)
        return code, [json.loads(line) for line in (tmp_path / "blocks.jsonl").read_text(encoding="utf-8").splitlines()]
    return macro, session, play


def test_each_gather_gets_only_its_own_settings(playing, tmp_path):
    macro, _, play = playing
    code, rows = play([plans.block("rose", 4), plans.block("rose", 4, ["fast"]), plans.block("rose", 4, ["field"])])
    assert code == 0 and [(seen["ai_gather_fast_moves"], seen["ai_gather_whole_field"], seen["wreath"]) for seen in macro.seen] == \
        [(False, False, False), (True, False, False), (False, True, False)]
    assert all(row["gathered"] and row["honey_after"] - row["honey_before"] == 10**6 for row in rows)
    assert [(tmp_path / "recordings" / row["recording"]).is_dir() for row in rows] == [True] * 3 and len({row["recording"] for row in rows}) == 3


def test_the_mask_plan_comes_out_clean(playing):
    _, _, play = playing
    code, rows = play(plans.masks(), plans.MASK_ITEMS)
    assert code == 0 and [row["trips"] for row in rows] == [1, 1, 0, 1]
    assert [row["items"] for row in rows] == [{}, {"gumdrops": 1}, {}, {}]
    assert gathering.mask_problems(rows) == [] and rows[-1]["worn_after"] == "diamond"


def test_gathers_that_never_start_end_the_sitting(playing):
    macro, _, play = playing
    macro.starts = False
    code, rows = play([plans.block("rose", 4)] * 4)
    assert code == 1 and len(rows) == 2 and not rows[0]["gathered"]


def test_taking_the_pc_back_ends_the_sitting(playing):
    macro, session, play = playing
    gather = macro.gather
    macro.gather = lambda *args, **kwargs: (gather(*args, **kwargs), setattr(session.run, "value", 0))
    code, rows = play([plans.block("rose", 4)] * 3)
    assert code == lab_session.HALTED and len(rows) == 1 and rows[0]["stopped"]


def test_the_lab_calls_the_macro_the_way_it_is_written():
    import modules.macro as macro_module

    real = macro_module.macro
    inspect.signature(real.gather).bind(None, "rose", {}, stopWhen=None)
    inspect.signature(real.rejoin).bind(None, "why", allowPublicFallback=False)
    inspect.signature(real.reset).bind(None, convert=True)
    for name in ("useQuestItems", "liveGatherReportEnabled", "getHoney", "runPath", "_applySettingsState", "adjustImage"):
        assert callable(getattr(real, name))
    text = (ROOT / "src/modules/macro/gather.py").read_text(encoding="utf-8")
    assert 'f"Gathering: {field.title()}"' in text and '"Gathering: Ended"' in text and '"Cooldown gathering finished"' in text


# --- results

def test_a_recording_can_be_measured(tmp_path):
    seen = gathering.measure(make_session(tmp_path, seconds=40.0, seed=7))
    assert seen["minutes"] == pytest.approx(40 / 60, abs=0.05) and 0 <= seen["no_target"] <= 1
    assert seen["tokens_per_min"] > 0 and 0 < seen["longest_lost"] <= 41


def rows_of(*blocks, **changes):
    return [{"block": number, "label": label, "field": field, "mask": None, "gathered": True, "stopped": False, "seconds": 400, "items": {},
             "measured": {"minutes": 4, "value_per_min": value, "tokens_per_min": 5, "no_target": 0.5, "longest_lost": 20, "farthest": 4, "moves_per_min": 30},
             "honey_per_hour": value * 1e8, "ended": "", **changes} for number, (label, field, value) in enumerate(blocks, 1)]


def test_one_pair_is_never_a_verdict():
    rows = rows_of(("normal", "rose", 10), ("fast", "rose", 20))
    assert "too few" in gathering.verdict(gathering.ratios(rows, "fast", lambda row: row["measured"]["value_per_min"]))
    assert "too few" in gathering.summary(rows)


@pytest.mark.parametrize("values, words", [((12, 13, 11), "better, +20%"), ((8, 9, 7), "worse, -20%"), ((12, 9, 13), "no clear difference")])
def test_every_pair_has_to_agree(values, words):
    rows = rows_of(*[pair for value in values for pair in (("normal", "rose", 10), ("fast", "rose", value))])
    assert gathering.verdict(gathering.ratios(rows, "fast", lambda row: row["measured"]["value_per_min"])).startswith(words)


def test_fields_are_never_compared_with_each_other():
    rows = rows_of(("normal", "rose", 10), ("fast", "clover", 20))
    assert gathering.ratios(rows, "fast", lambda row: row["measured"]["value_per_min"]) == []


def test_a_gather_that_was_cut_off_does_not_count():
    rows = rows_of(("normal", "rose", 10)) + rows_of(("fast", "rose", 1), stopped=True)
    assert gathering.ratios(rows, "fast", lambda row: 1) == [] and "stopped" in gathering.summary(rows)


def test_a_needless_or_missing_mask_trip_is_reported():
    def row(number, before, after, trips):
        return {"block": number, "field": "clover", "mask": "gummy", "worn_before": before, "worn_after": after, "trips": trips, "gathered": True, "stopped": False}
    assert gathering.mask_problems([row(1, "diamond", "gummy", 1), row(2, "gummy", "gummy", 0)]) == []
    assert "expected 0" in gathering.mask_problems([row(1, "gummy", "gummy", 1)])[0]
    assert len(gathering.mask_problems([row(1, "diamond", "diamond", 0)])) == 2


# --- starting a sitting, and rejoining

@pytest.fixture
def stubs(monkeypatch, tmp_path):
    (tmp_path / "checkout" / "src").mkdir(parents=True)
    for name in ("GAME", "GAME_ITEMS", "REJOIN"):
        monkeypatch.setattr(runner, name, tmp_path / f"{name.lower()}.py")
    monkeypatch.setattr(runner, "prepare", lambda checkout, commit: None)
    monkeypatch.setattr(runner, "commit_id", lambda name: "a" * 40)
    monkeypatch.setattr(runner, "macro_running", lambda: False)

    def install(**scripts):
        for name, text in scripts.items():
            (tmp_path / f"{name}.py").write_text("import json, pathlib, sys\n" + text, encoding="utf-8")
    return install


def test_a_sitting_is_played_and_summed_up(stubs, tmp_path):
    row = rows_of(("normal", "rose", 10))[0]
    row.update(measured=None, recording=None, honey_before=1, honey_after=2)
    stubs(gather_game=f"assert json.load(open(sys.argv[1]))['hive'] == 1\nprint('played')\nopen(sys.argv[2] + '/blocks.jsonl', 'w').write({json.dumps(row)!r})")
    said, store = [], jobs.Store(tmp_path / "lab")
    assert gathering.run(store, tmp_path / "checkout", "check", plans.check(), hive=1, say=said.append) == 0
    folder, = gathering.sittings(store)
    assert "played" in said[1] and "rose" in (folder / "summary.txt").read_text(encoding="utf-8")


def test_the_running_macro_blocks_a_sitting(stubs, tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "macro_running", lambda: True)
    assert gathering.run(jobs.Store(tmp_path / "lab"), tmp_path / "checkout", "check", plans.check(), say=lambda _: None) == 1


ONLY_AFTER_REJOIN = ("there = pathlib.Path(sys.argv[2]).parent / 'joined'\nif not there.exists(): raise SystemExit(4)\n"
                     "assert json.load(open(sys.argv[1]))['hive'] == 3\n"
                     "open(sys.argv[2] + '/attempts.jsonl', 'a').write(json.dumps({'outcome': 'pass', 'seconds': 4}) + '\\n')\n")


def work(store, tmp_path, **options):
    said = []
    return runner.work(store, tmp_path / "checkout", say=said.append, **options), said


def test_a_disconnect_is_followed_by_the_same_job(stubs, tmp_path):
    stubs(game=ONLY_AFTER_REJOIN, rejoin="path = pathlib.Path(sys.argv[1])\n(path.parent.parent / 'joined').touch()\n"
                                         "path.write_text(json.dumps({'rejoined': True, 'hive': 3}))\n")
    store = jobs.Store(tmp_path / "lab")
    store.add("field:rose", "a" * 40, 1)
    assert work(store, tmp_path, rejoining=True)[0] == 0
    assert jobs.summary(store)["field:rose", "a" * 40]["passes"] == 1


@pytest.mark.parametrize("answer, code, starts", [({"rejoined": False, "why": "no link"}, runner.GAME_CLOSED, 1),
                                                  ({"rejoined": False, "why": "", "stopped": True}, runner.HALTED, 1),
                                                  ({"rejoined": True, "hive": 3}, runner.GAME_CLOSED, runner.REJOINS)])
def test_rejoining_gives_up(stubs, tmp_path, answer, code, starts):
    stubs(game="raise SystemExit(4)", rejoin=f"path = pathlib.Path(sys.argv[1])\nopen(path.parent.parent / 'starts', 'a').write('x')\npath.write_text({json.dumps(answer)!r})")
    store = jobs.Store(tmp_path / "lab")
    store.add("field:rose", "a" * 40, 1)
    assert work(store, tmp_path, rejoining=True)[0] == code and len(store.waiting()) == 1
    assert len((tmp_path / "lab" / "results" / "starts").read_text()) == starts


def test_without_rejoin_a_closed_game_ends_the_run(stubs, tmp_path):
    stubs(game="raise SystemExit(4)", rejoin="raise SystemExit('never started')")
    store = jobs.Store(tmp_path / "lab")
    store.add("field:rose", "a" * 40, 1)
    assert work(store, tmp_path)[0] == runner.GAME_CLOSED and not list((tmp_path / "lab" / "results").glob("rejoin-*"))


def test_jobs_with_items_use_the_script_that_counts_them(stubs, tmp_path):
    stubs(game="raise SystemExit(5)", game_items="open(sys.argv[2] + '/attempts.jsonl', 'a').write(json.dumps({'outcome': 'pass', 'seconds': 4}) + '\\n')\n")
    store = jobs.Store(tmp_path / "lab")
    store.add("mask:gummy", "a" * 40, 1, items={"gumdrops": 1})
    assert work(store, tmp_path)[0] == 0


def test_only_a_private_server_is_ever_joined():
    asked = []
    macro = SimpleNamespace(setdat={"private_server_link": " ", "hive_number": 2}, rejoin=lambda why, **options: asked.append(options) or True)
    session = SimpleNamespace(macro=macro)
    assert not rejoin.rejoin(session)["rejoined"] and not asked
    macro.setdat["private_server_link"] = "a link"
    assert rejoin.rejoin(session) == {"rejoined": True, "why": "", "hive": 2} and asked == [{"allowPublicFallback": False}]


def test_exit_codes_match():
    assert (lab_session.BUSY, lab_session.GAME_CLOSED, lab_session.HALTED) == (game.BUSY, game.GAME_CLOSED, game.HALTED)
