"""Plays a list of gathers in the game, one settings change apart. `python -m lab gather` starts it; don't do it by hand.

  python gather_game.py <plan.json> <results folder>      with the checkout's src/ as the working directory

These are the macro's own gathers: travel, gather, walk back and convert. It runs in the lab's checkout on a copy of the
player's settings, so nothing has to be put back afterwards. Everything else the macro could start in between is off.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import statistics
import sys
import time
import traceback
from pathlib import Path

import session as lab_session
from plans import GATHER, SWITCHES

# Nothing but the gather: no hunts, boosts or balloon, and every gather converts, so that its honey can be counted.
QUIET = {"macro_mode": "normal", "mask_auto_equip": False, "convert_balloon": "never", "convert_max_backpack": 0, "stinger_hunt": False,
         "moon_sprouts_enable": False, "fireflies": False, "wreath": False, "Auto_Field_Boost": False, "mondo_buff": False,
         "sticker_stack": False, **dict.fromkeys(SWITCHES.values(), False)}
FIELD_QUIET = {"goo": False, "plant_sprout": False, "use_whirlwig_fallback": False, "infinite_gather": False, "honey_wreath_return": False}


class Listener:
    """The session's log, which also notes when the gather began and why it ended."""

    def __init__(self, log):
        self.log, self.began, self.ended, self.trips = log, None, None, 0

    def webhook(self, title, text="", *args, **kwargs):
        if str(title) == "Gathering: Ended" or str(title).startswith(("Cooldown gathering", "Gathering: interrupted")):
            self.ended = str(text)
        elif str(title).startswith("Gathering: ") and self.began is None:
            self.began = time.time()
        return self.log.webhook(title, text, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self.log, name)


def honey(macro):
    """The honey total; one reading can lose a digit, so the middle of five."""
    readings = []
    for _ in range(5):
        readings.append(macro.getHoney())
        time.sleep(0.2)
    readings = [value for value in readings if value]
    return statistics.median_low(readings) if readings else None


class Blocks:
    def __init__(self, session, results, items):
        from modules.misc import replay_log, worn_mask

        self.session, self.macro, self.results = session, session.macro, results
        self.recordings, self.worn = replay_log.replays_dir(), worn_mask.look
        self.usual = copy.deepcopy(self.macro.setdat)
        self.items = self.macro.useItemInInventory = lab_session.ItemBudget(self.macro.useItemInInventory, items, results)
        self.macro.useQuestItems = lambda _moment: None
        self.macro.liveGatherReportEnabled = lambda: False  # it posts to Discord on its own
        self.plain_log, self.log = self.macro.logger, None

    def prepare(self, settings):
        self.macro.setdat.clear()
        self.macro.setdat.update(copy.deepcopy(self.usual))
        self.macro.setdat.update(QUIET)
        self.macro.setdat.update(settings)
        self.macro._applySettingsState()

    def to_hive(self):
        self.prepare({})
        # With an empty bag there is nothing to convert, which also counts as a failed reset, so ask again without.
        return (self.macro.reset(convert=True) or self.macro.reset(convert=False)) and self.session.run.value

    def play(self, number, block):
        macro, before = self.macro, set(self.recordings.glob("*")) if self.recordings.is_dir() else set()
        self.prepare(block["settings"])
        self.log = macro.logger = Listener(self.plain_log)
        run_path = macro.runPath

        def watched(name, *args, **kwargs):
            self.log.trips += str(name).startswith("masks/")
            return run_path(name, *args, **kwargs)

        macro.runPath = watched
        after = block.get("stop_after")
        stop = (lambda: self.log.began is not None and time.time() - self.log.began >= after) if after else None
        row = {"block": number, "label": block["label"], "field": block["field"], "mask": block.get("mask"), "at": time.time(),
               "worn_before": self.worn(macro), "honey_before": honey(macro)}
        spent = dict(self.items.spent)
        guard = getattr(self.session, "lab_guard", None)
        losses, away = (guard.losses, guard.away) if guard else (0, 0)
        try:
            macro.gather(block["field"], {**GATHER, **block.get("gather", {}), **FIELD_QUIET, "mins": block["mins"]}, stopWhen=stop)
        except Exception:
            traceback.print_exc()
            row["error"] = traceback.format_exc(limit=-2)
        finally:
            macro.runPath = run_path
            macro.keyboard.releaseMovement()
        self.usual["hive_number"] = macro.setdat["hive_number"]  # the macro corrects it when it finds another hive is ours
        row["seconds"] = round(time.time() - row["at"], 1)
        row.update(gathered=self.log.began is not None and self.log.ended is not None, ended=self.log.ended, trips=self.log.trips,
                   honey_after=honey(macro), worn_after=self.worn(macro),
                   items={name: count - spent.get(name, 0) for name, count in self.items.spent.items() if count > spent.get(name, 0)})
        if guard:
            row.update(interruptions=guard.losses - losses, away=round(guard.away - away, 1))
        row["recording"] = self.keep_recording(before, f"{number:02d}-{block['field'].replace(' ', '_')}-{block['label'].replace(' ', '_')}")
        self.session.picture(f"{number:02d}-end")
        return row

    def keep_recording(self, before, name):
        made = sorted(set(self.recordings.glob("*")) - before) if self.recordings.is_dir() else []
        for number, folder in enumerate(made):
            shutil.move(str(folder), str(self.results / "recordings" / (name if number == 0 else f"{name}-{number + 1}")))
        return name if made else None


def play(session, plan, results):
    (results / "recordings").mkdir(parents=True, exist_ok=True)
    blocks, failures = Blocks(session, results, plan.get("items")), 0
    if not blocks.to_hive():
        print("Couldn't get to the hive. If another hive is yours, start again with --hive N.", flush=True)
        return lab_session.HALTED
    for number, block in enumerate(plan["blocks"], 1):
        print(f"=== {number}/{len(plan['blocks'])}: {block['field']}, {block['label']}", flush=True)
        row = blocks.play(number, block)
        stopped = not session.run.value
        row["stopped"] = stopped
        with open(results / "blocks.jsonl", "a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")
        if session.apps.robloxWindowGone():
            return lab_session.GAME_CLOSED
        if stopped:
            return lab_session.HALTED
        failures = 0 if row["gathered"] else failures + 1
        if failures == 2:
            print("Two gathers in a row never started, so the rest are skipped.", flush=True)
            return 1
    return 0


def main(plan_file, results):
    lab_session.put_source_first()
    os.environ["FUZZY_RECORD_REPLAY"] = "1"
    plan, results = lab_session.read_json(plan_file), Path(results)
    try:
        with lab_session.open_session(plan.get("hive"), results) as session:
            return play(session, plan, results)
    except lab_session.NotReady as why:
        print(why, flush=True)
        return why.code


if __name__ == "__main__":
    code = main(*sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the macro's helper threads would keep the process open
