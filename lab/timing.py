"""Where a route's seconds go, without the game: runs the path file against a fake keyboard and a fake clock.

  python -m lab timing                    every cannon, collect and return route, slowest first
  python -m lab timing "collect/rose"     the steps of one route

Walks are timed at the base speed of 28 and prompts are taken as found at once, so these are best cases.
Turns and waits are split: "turn" is pressing camera keys, "still" is waiting with no key held (in the air after
opening the glider counts too, so a still wait is a place to look, not proof of waste).
"""
from __future__ import annotations

import os
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = ("cannon_to_field", "ramp_to_field", "collect", "field_to_hive", "field_to_hive_fast", "masks")
CAMERA = {",", ".", "pageup", "pagedown", "i", "o"}
BASE_SPEED = 28
PRESS, SLOW_PRESS = 0.02, 0.28  # slowPress holds for 0.08 s and pyautogui's pause adds 0.1 s to each event
EVENT_PAUSE = 0.1
MAX_SECONDS = 600


class TooLong(Exception):
    pass


class Trace:
    def __init__(self):
        self.now, self.held, self.steps = 0.0, set(), []

    def add(self, kind, seconds, what):
        self.now += seconds
        self.steps.append((kind, seconds, what))
        if self.now > MAX_SECONDS:
            raise TooLong

    def wait(self, seconds, what="sleep"):
        self.add("moving" if self.held - {"e"} else "still", seconds, what)

    def totals(self):
        total = defaultdict(float)
        for kind, seconds, _ in self.steps:
            total[kind] += seconds
        return total


class FakeKeyboard:
    ws = BASE_SPEED

    def __init__(self, trace):
        self.trace = trace

    def _tap(self, key, seconds, what):
        kind = "turn" if key in CAMERA else "moving" if self.trace.held or key in "wasd" else "press"
        self.trace.add(kind, seconds, f"{what} {key}")

    def press(self, key, delay=PRESS):
        self._tap(key, delay, "press")

    def slowPress(self, key):
        self._tap(key, SLOW_PRESS, "slowPress")

    def keyDown(self, key, pause=True):
        self.trace.held.add(key)
        if pause:
            self.trace.add("press", EVENT_PAUSE, f"keyDown {key}")

    def keyUp(self, key, pause=True):
        self.trace.held.discard(key)
        if pause:
            self.trace.add("press", EVENT_PAUSE, f"keyUp {key}")

    def walk(self, key, seconds, *_args, **_kwargs):
        self.trace.add("walk", seconds, f"walk {key}")

    def multiWalk(self, keys, seconds, *_args, **_kwargs):
        self.trace.add("walk", seconds, f"walk {'+'.join(keys)}")

    def tileWalk(self, key, tiles, *_args, **_kwargs):
        self.trace.add("walk", tiles * 4 / BASE_SPEED, f"walk {key}")

    def multiTileWalk(self, keys, tiles, *_args, **_kwargs):
        self.trace.add("walk", tiles * 4 / BASE_SPEED, f"walk {'+'.join(keys)}")

    def tileWait(self, tiles, *_args, **_kwargs):
        self.trace.wait(tiles * 4 / BASE_SPEED, "tileWait")

    def hold(self, seconds):
        self.trace.wait(seconds, "hold")

    predictiveTimeWait = timeWait = hold

    def currentSpeed(self):
        return BASE_SPEED

    getMoveSpeed = currentSpeed

    def releaseMovement(self):
        self.trace.held.clear()


class FakeClock:
    def __init__(self, trace):
        self.trace = trace

    def sleep(self, seconds):
        self.trace.wait(seconds)

    def time(self):
        self.trace.now += 0.001  # so that a loop waiting for a time to pass ends
        return self.trace.now

    monotonic = perf_counter = time


class FakeMacro:
    """Enough of the macro for path files. Anything else is a call that does nothing and finds what it looks for."""

    def __init__(self, root, trace):
        self.root, self.trace = root, trace
        self.keyboard, self.clock = FakeKeyboard(trace), FakeClock(trace)
        self.setdat = {"movespeed": BASE_SPEED, "hive_number": 3}

    def runPath(self, name, fileMustExist=True):
        path = self.root / "paths" / f"{name}.py"
        if not fileMustExist and not path.is_file():
            return None
        names = {"self": self, "sleep": self.clock.sleep, "time": self.clock, "os": os, "ws": BASE_SPEED}
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), names)
        return names.get("result")

    def goToField(self, field, faceDir="default", **_kwargs):
        self.runPath(f"cannon_to_field/{field}")
        return True

    def playRoute(self, steps, movespeed=None):
        for action, value in steps:
            if action == "wait":
                camera_only = self.trace.held and self.trace.held <= CAMERA
                self.trace.add("turn" if camera_only else "moving" if self.trace.held else "still", value, "recorded")
            elif action == "down":
                self.keyboard.keyDown(value, False)
                self.trace.add("press", 0, f"recorded {value}")
            elif action == "up":
                self.keyboard.keyUp(value, False)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: True


def trace_route(name, root=ROOT):
    trace = Trace()
    try:
        FakeMacro(root, trace).runPath(name)
    except TooLong:
        trace.steps.append(("note", 0, "stopped after 10 minutes of fake time"))
    return trace


def lead_in(trace):
    """Seconds spent before the first E, the cannon's, while the player stands still. 0 if the route walks first."""
    total = 0.0
    for _kind, seconds, what in trace.steps:
        if what.endswith(" e"):
            return total
        if what.startswith("walk"):
            break
        total += seconds
    return 0.0


def report(root=ROOT):
    rows = []
    for group in GROUPS:
        for path in sorted((root / "paths" / group).glob("*.py")):
            name = f"{group}/{path.stem}"
            try:
                trace = trace_route(name, root)
            except Exception as error:  # a route that needs the live game
                rows.append((name, None, str(error)))
                continue
            rows.append((name, trace, ""))
    return rows


def main(name=None):
    if name:
        trace = trace_route(name)
        for kind, seconds, what in trace.steps:
            print(f"{seconds:7.2f}  {kind:7} {what}")
        print(f"{trace.now:7.2f}  total")
        return 0
    rows = report()
    print(f"{'route':42}{'total':>7}{'walk':>7}{'moving':>8}{'still':>7}{'turn':>6}{'press':>7}")
    for route, trace, error in sorted(rows, key=lambda row: -(row[1].now if row[1] else 0)):
        if trace is None:
            print(f"{route:42} can't be traced: {error}")
            continue
        total = trace.totals()
        print(f"{route:42}{trace.now:7.1f}{total['walk']:7.1f}{total['moving']:8.1f}{total['still']:7.1f}{total['turn']:6.2f}{total['press']:7.1f}")
    return 0
