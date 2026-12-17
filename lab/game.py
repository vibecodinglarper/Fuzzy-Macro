"""One job in the game. The runner starts it inside the checkout under test; don't start it by hand.

  python game.py <job.json> <results folder>      with the checkout's src/ as the working directory

Each attempt goes back to the hive, runs one route and checks where it ended. It never presses E at a destination, never
converts, never buys and never uses an item. Placing a sprinkler, the macro's own check for being in a field, is free.
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

GIVE_UP_AFTER = 3  # failures in a row, without any pass
BUSY, GAME_CLOSED, HALTED = 3, 4, 5
PASS, FAIL, SETUP, STOPPED = "pass", "fail", "setup", "stopped"
DISTURBED = "disturbed"  # another window came up in the middle, so the attempt says nothing and is played again


NO_DATA = {"blender": (["open"], "d"), "sticker_printer": (["inspect", "stick", "print"], "w")}  # as in collectibles.py


class SetupFailed(Exception):
    """The route under test never got its turn."""


class Attempts:
    def __init__(self, session, results, test):
        self.session, self.macro, self.results = session, session.macro, results
        self.kind, _, self.name = test.partition(":")
        self.guard = None
        self.macro.setdat["sprinkler_type"] = ""  # one sprinkler is enough to see if this is the field
        self.macro.useItemInInventory = self.no_items

    @staticmethod
    def no_items(*_args, **_kwargs):
        raise SetupFailed("the route wanted to use an item, which tests never do")

    def ready(self, done, what):
        if not self.session.run.value:
            raise InterruptedError
        if not done:
            raise SetupFailed(what)

    def to_hive(self):
        self.macro.location = "collect"
        self.ready(self.macro.reset(convert=False), "reset didn't end at the hive")

    def to_start(self, field=""):
        self.macro.location = "collect"
        self.ready(self.macro.travelToField(field, "Test"), "never got to the cannon")

    def in_field(self):
        time.sleep(0.4)
        return bool(self.macro.placeSprinkler())

    # Each test returns (passed, seconds the route took, what was seen at the end).
    def reset(self):
        start = time.time()
        self.to_hive()
        return True, time.time() - start, "at the hive"

    def field(self):
        self.to_start(self.name)
        start = time.time()
        self.macro.goToField(self.name)
        took = time.time() - start
        return self.in_field(), took, "sprinkler"

    def ramp(self):
        self.macro.setdat["walk_to_fields"] = True
        try:
            return self.field()
        finally:
            self.macro.setdat["walk_to_fields"] = False

    def between(self):
        start, _, target = self.name.partition("/")
        self.to_start(start)
        self.macro.goToField(start, "north")
        self.ready(self.in_field(), f"never landed in {start}")
        began = time.time()
        self.macro.runPath(f"field_to_field/{self.name}")
        took = time.time() - began
        return self.in_field(), took, "sprinkler"

    def quest(self):
        from modules.macro.game_data import fieldTripFields

        if self.name == "mother bear":  # walks from the hive, like the macro does
            self.to_hive()
        else:
            self.to_start(fieldTripFields.get(self.name, ""))
        start = time.time()
        self.macro.runPath(f"quests/{self.name}")
        took = time.time() - start
        for _ in range(4):
            time.sleep(0.6)
            if self.macro.isBesideE(["talk", *self.name.split(" ")]):
                return True, took, self.macro.getTextBesideE()
        return False, took, self.macro.getTextBesideE()

    def _home(self, folder):
        landed, _, _ = self.field()
        self.ready(landed, f"never landed in {self.name}")
        start = time.time()
        self.macro.faceDirection(self.name, "south")
        self.macro.runPath(f"{folder}/{self.name}")
        # Like the macro: left along the hives until the "Make Honey" prompt, then a moment in case it was overrun.
        at_hive = False
        try:
            self.macro.keyboard.keyDown("a", False)
            deadline = time.time() + 10
            while time.time() < deadline and self.session.run.value and not at_hive:
                at_hive = bool(self.macro.isBesideEImage("makehoney"))
        finally:
            self.macro.keyboard.keyUp("a", False)
        time.sleep(0.4)
        at_hive = at_hive and bool(self.macro.isBesideEImage("makehoney"))
        return at_hive, time.time() - start, self.macro.getTextBesideE()

    def home(self):
        return self._home("field_to_hive")

    def fasthome(self):
        return self._home("field_to_hive_fast")

    def collect(self):
        from modules.macro.game_data import fieldTripFields, mergedCollectData

        words, nudge = mergedCollectData.get(self.name) and mergedCollectData[self.name][:2] or NO_DATA[self.name]
        if self.name in ("honey_dispenser", "gingerbread"):
            self.to_hive()
        else:
            self.to_start(fieldTripFields.get(self.name, ""))
        start = time.time()
        self.macro.runPath(f"collect/{self.name}")
        reached = self.macro.isBesideE(words)
        for _ in range(6 if nudge else 0):
            if reached or not self.session.run.value:
                break
            self.macro.keyboard.walk(nudge, 0.2)
            reached = self.macro.isBesideE(words)
        return bool(reached), time.time() - start, self.macro.getTextBesideE()

    def mask(self):
        self.ready(self.session.to_start(self.name), "never got to the start of the route")
        start = time.time()
        self.macro.runPath(f"masks/{self.name}")
        took = time.time() - start
        for _ in range(5):  # the prompt slides in, and "shop" is sometimes read as "snop"
            seen = self.macro.getTextBesideE()
            there = any(word in seen for word in ("shop", "snop", "equip"))
            if there or not self.session.run.value:
                break
            time.sleep(0.4)
        return there, took, seen

    def run(self, number):
        started = time.time()
        row = {"attempt": number, "at": started, "seconds": 0, "seen": ""}
        self.session.pictures = self.results
        losses = self.guard.losses if self.guard else 0
        try:
            passed, row["seconds"], row["seen"] = getattr(self, self.kind)()
            row["outcome"] = PASS if passed else FAIL
            if not self.session.run.value:
                raise InterruptedError
        except InterruptedError:
            row["outcome"] = STOPPED
        except SetupFailed as why:
            row.update(outcome=SETUP, seen=str(why))
        except Exception:
            traceback.print_exc()
            row.update(outcome=SETUP, seen=traceback.format_exc(limit=-2))
        finally:
            self.macro.keyboard.releaseMovement()
        if self.guard and self.guard.losses > losses and row["outcome"] != STOPPED:
            row.update(outcome=DISTURBED, would_be=row["outcome"])
        self.session.picture(f"{number:03d}-{row['outcome']}")
        row["total"] = round(time.time() - started, 1)
        row["seconds"] = round(row["seconds"], 2)
        return row


def main(job_file, results):
    sys.path.insert(0, os.getcwd())
    import multiprocessing

    import focus
    from modules.misc import appManager, settingsManager
    from modules.submacros import routeTools

    job, results = json.loads(Path(job_file).read_text(encoding="utf-8")), Path(results)
    lock = routeTools.take_lock()
    if lock is None:
        print("Another route tool is using Roblox.")
        return BUSY
    if appManager.robloxWindowGone():
        print("Roblox isn't open.")
        return GAME_CLOSED
    manager = multiprocessing.Manager()
    session = None
    try:
        options = SimpleNamespace(action="lab", mask=None, hive=job.get("hive"))
        session = routeTools.Session(options, manager.Value("c", ""), Path(settingsManager.getProjectRoot()))
        guard = focus.install(session)
        if not session.start():
            return HALTED
        attempts, rows = Attempts(session, results, job["test"]), []
        attempts.guard = guard
        for number in range(1, job["runs"] * 2 + 1):  # disturbed ones are played again, up to twice the runs in all
            row = attempts.run(number)
            if row["outcome"] != DISTURBED:
                rows.append(row)
            with open(results / "attempts.jsonl", "a", encoding="utf-8") as file:
                file.write(json.dumps(row) + "\n")
            print(f"{job['test']} {number} ({len(rows)}/{job['runs']}): {row['outcome']} {row['seconds']} s, saw {row['seen']!r}", flush=True)
            if appManager.robloxWindowGone():
                return GAME_CLOSED
            if row["outcome"] == STOPPED:
                return HALTED
            if len(rows) == GIVE_UP_AFTER and all(past["outcome"] != PASS for past in rows):
                print("No pass in the first three tries, so the rest are skipped.")
                break
            if len(rows) == job["runs"]:
                break
        return 0
    finally:
        if session:
            session.macro.keyboard.releaseMovement()
            session.run.value = 0
        manager.shutdown()
        lock.close()


if __name__ == "__main__":
    code = main(*sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the macro's helper threads would keep the process open
