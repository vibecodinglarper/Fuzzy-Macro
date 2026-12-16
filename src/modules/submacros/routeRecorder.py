"""Record a walk to a mask shop once, so the macro can repeat it.

Run from src/, with the macro stopped:  python -m modules.submacros.routeRecorder diamond
Then, in Roblox, stand at the red cannon with its E prompt showing, facing as the macro does after a reset.
F7 starts (high beep). F7 again stops and saves (two beeps). Do it as often as you like: every take is kept in
paths/masks/takes, and the last one becomes the route. A long low beep means no keys were recorded.
Turn only with the , and . keys: mouse movement isn't recorded. Stop when the shop is open on the mask.
F9 closes the recorder, saving a take that is still running. Only the keys in KEYS are recorded, only in Roblox.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

KEYS = ("w", "a", "s", "d", "e", "space", ",", ".", "pageup", "pagedown", "i", "o")
TOGGLE_KEYS, CLOSE_KEY = ("f7", "f8"), "f9"
_PYNPUT_NAMES = {"page_up": "pageup", "page_down": "pagedown"}


def key_name(key):
    name = getattr(key, "char", None) or getattr(key, "name", None) or ""
    name = name.lower()
    return _PYNPUT_NAMES.get(name, name)


class Recording:
    def __init__(self):
        self.steps = []
        self._held = set()
        self._last = None
        self.ignored = 0  # presses made while another window was in front

    def event(self, key, down, now, in_roblox=True):
        # A held key repeats its press, and a key held since before the recording only releases.
        if key not in KEYS or down == (key in self._held):
            return
        if down and not in_roblox:
            self.ignored += 1
            return
        if self._last is not None:
            self.steps.append(("wait", round(now - self._last, 3)))
        self._last = now
        (self._held.add if down else self._held.discard)(key)
        self.steps.append(("down" if down else "up", key))

    def finish(self):
        return self.steps + [("up", key) for key in sorted(self._held)]


def route_source(steps, movespeed):
    lines = "".join(f"    {step!r},\n" for step in steps)
    return (f"# Recorded with modules.submacros.routeRecorder. Starts at the red cannon, ends with the shop open on the mask.\n"
            f"self.playRoute([\n{lines}], movespeed={movespeed!r})\n")


def beep(*tones):
    """(pitch, milliseconds) each, from a thread so the keyboard hook isn't held up."""
    if sys.platform != "win32":
        return
    import winsound

    threading.Thread(target=lambda: [winsound.Beep(*tone) for tone in tones], daemon=True).start()


class Recorder:
    """Turns key events into takes; `save` gets the steps of each finished take that has any."""

    def __init__(self, save, in_roblox):
        self.save, self.in_roblox = save, in_roblox
        self.take = None
        self._down = set()  # recorder keys held now, so that a held F7 counts once

    def press(self, key):
        """Returns False when the recorder should close."""
        name, now = key_name(key), time.perf_counter()
        if name in TOGGLE_KEYS or name == CLOSE_KEY:
            if name in self._down:
                return None
            self._down.add(name)
            if self.take is not None:
                self.stop()
            elif name in TOGGLE_KEYS:
                self.take = Recording()
                beep((1200, 150))
                print("Recording. F7 stops and saves.", flush=True)
            return False if name == CLOSE_KEY else None
        if self.take is not None:
            self.take.event(name, True, now, self.in_roblox())
        return None

    def release(self, key):
        name = key_name(key)
        self._down.discard(name)
        if self.take is not None:
            self.take.event(name, False, time.perf_counter())

    def stop(self):
        take, self.take = self.take, None
        steps = take.finish()
        if steps:
            beep((900, 120), (1400, 120))
            self.save(steps)
        else:
            beep((300, 700))
            print(f"That take has no keys in it ({take.ignored} pressed outside Roblox). Press F7 to try again.", flush=True)


def save_take(folder, mask, steps, movespeed):
    """Keep the take under its own number and make it the route."""
    takes = folder / "takes"
    takes.mkdir(parents=True, exist_ok=True)
    number = 1
    while (takes / f"{mask}-{number}.py").exists():
        number += 1
    source = route_source(steps, movespeed)
    (takes / f"{mask}-{number}.py").write_text(source, encoding="utf-8")
    (folder / f"{mask}.py").write_text(source, encoding="utf-8")
    seconds = sum(value for action, value in steps if action == "wait")
    presses = sum(1 for action, _ in steps if action == "down")
    print(f"Saved take {number}: {seconds:.1f} seconds, {presses} key presses.", flush=True)


def main(argv):
    from modules.misc import appManager, settingsManager
    from modules.misc.mask_choice import MASKS
    from pynput import keyboard

    if len(argv) != 1 or argv[0].lower() not in MASKS:
        print("Usage: python -m modules.submacros.routeRecorder <" + "|".join(MASKS) + ">")
        return 2
    mask = argv[0].lower()
    folder = Path(settingsManager.getProjectRoot()) / "paths" / "masks"
    movespeed = float(settingsManager.loadMacroProfile()["settings"].get("movespeed", 0) or 0)
    focused = [appManager.isAppFocused()]
    recorder = Recorder(lambda steps: save_take(folder, mask, steps, movespeed), lambda: focused[0])
    print(__doc__.split("\n\n", 1)[1])
    print(f"Ready for the {mask.title()} Mask route. Press F7 at the cannon to start.", flush=True)
    with keyboard.Listener(on_press=recorder.press, on_release=recorder.release) as listener:
        while listener.is_alive():
            # Too slow to ask on every key press, which would spoil the timing.
            focused[0] = appManager.isAppFocused()
            time.sleep(0.1)
    print("Recorder closed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
