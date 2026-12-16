"""Record a walk to a mask shop once, so the macro can repeat it.

Run from src/, with the macro stopped:  python -m modules.submacros.routeRecorder diamond
Then, in Roblox, stand at the red cannon with its E prompt showing, facing as the macro does after a reset,
press F7 and go. F7 again starts over.
Turn only with the , and . keys: mouse movement isn't recorded. Stop when the shop is open on the mask.
F8 saves, F9 throws the recording away. Only the keys in KEYS are ever recorded, and only while Roblox
is in front.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

KEYS = ("w", "a", "s", "d", "e", "space", ",", ".", "pageup", "pagedown", "i", "o")
START_KEY, SAVE_KEY, CANCEL_KEY = "f7", "f8", "f9"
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

    def event(self, key, down, now, in_roblox=True):
        # A held key repeats its press, and a key held since before the recording only releases.
        if key not in KEYS or down == (key in self._held) or (down and not in_roblox):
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


def record():
    """The recorded steps, or None if it was thrown away."""
    from modules.misc import appManager
    from pynput import keyboard

    current, saved, focused = [None], [], [appManager.isAppFocused()]

    def press(key):
        name = key_name(key)
        if name in (SAVE_KEY, CANCEL_KEY):
            saved.append(name == SAVE_KEY)
            return False
        if name == START_KEY:
            current[0] = Recording()
            print("Recording. F8 saves, F9 cancels, F7 starts over.", flush=True)
        elif current[0]:
            current[0].event(name, True, time.perf_counter(), focused[0])

    def release(key):
        if current[0]:
            current[0].event(key_name(key), False, time.perf_counter())

    with keyboard.Listener(on_press=press, on_release=release) as listener:
        while listener.is_alive():
            # Too slow to ask on every key press, which would spoil the timing.
            focused[0] = appManager.isAppFocused()
            time.sleep(0.1)
    return current[0].finish() if saved and saved[0] and current[0] else None


def main(argv):
    from modules.misc import settingsManager
    from modules.misc.mask_choice import MASKS

    if len(argv) != 1 or argv[0].lower() not in MASKS:
        print("Usage: python -m modules.submacros.routeRecorder <" + "|".join(MASKS) + ">")
        return 2
    mask = argv[0].lower()
    target = Path(settingsManager.getProjectRoot()) / "paths" / "masks" / f"{mask}.py"
    print(__doc__.split("\n\n", 1)[1])
    print(f"Ready for the {mask.title()} Mask route. Press F7 at the cannon to start.", flush=True)
    steps = record()
    if not steps:
        print("Nothing saved.")
        return 1
    if target.exists():
        target.replace(target.with_suffix(".old"))
        print(f"The previous route is now {target.with_suffix('.old').name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    movespeed = float(settingsManager.loadMacroProfile()["settings"].get("movespeed", 0) or 0)
    target.write_text(route_source(steps, movespeed), encoding="utf-8")
    print(f"Saved {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
