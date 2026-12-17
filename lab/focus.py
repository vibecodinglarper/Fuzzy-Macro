"""Keeps a test going when another window comes to the front, on a PC where other programs open windows on their own.

Loaded by the lab's game scripts inside the checkout under test. While Roblox isn't in front nothing is pressed: the run is
paused, and key presses and clicks are dropped. Once nobody has touched the keyboard or mouse for a moment, Roblox is
brought back and the run goes on. F3 still stops it. Windows only; elsewhere the route tools' own guard stays.
"""
from __future__ import annotations

import ctypes
import sys
import time

RUNNING, PAUSED = 2, 6
QUIET = 2.0  # seconds without input from anyone else before Roblox is brought back
GIVE_UP = 900  # seconds that another window may keep the front
TICK = 0.02


class Guard:
    def __init__(self, session, focused, idle, bring_back, release, clock=time.monotonic, sleep=time.sleep):
        self.session, self.focused, self.idle, self.bring_back, self.release = session, focused, idle, bring_back, release
        self.clock, self.sleep = clock, sleep
        self.losses, self.away = 0, 0.0

    def watch(self):
        run = self.session.run
        while run.value:
            if self.focused() or run.value != RUNNING:
                self.sleep(TICK)
                continue
            self.lost()

    def lost(self):
        run, began = self.session.run, self.clock()
        self.losses += 1
        run.value = PAUSED
        self.release()
        while run.value:
            if self.focused():
                self.sleep(0.3)  # the window needs a moment before it takes keys
                if self.focused():
                    break
            elif self.clock() - began > GIVE_UP:
                self.session.stop("another window kept the front")
                return
            elif self.idle() >= QUIET:
                self.bring_back()
            self.sleep(0.2)
        self.away += self.clock() - began
        if run.value == PAUSED:
            run.value = RUNNING
            print(f"{time.strftime('[%H:%M:%S]')} another window was in front for {self.clock() - began:.1f} s; going on", flush=True)


def bring_to_front(apps):
    """Windows lets a background program do this only when it shares its input queue with the window in front."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    if apps.openApp("Roblox"):
        return True
    windows = apps._robloxWindows()
    if not windows:
        return False
    target, front = user32.GetAncestor(windows[0], 2), user32.GetForegroundWindow()
    mine, theirs = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(front, None) if front else 0
    attached = bool(theirs and theirs != mine and user32.AttachThreadInput(mine, theirs, True))
    try:
        user32.BringWindowToTop(target)
        user32.SetForegroundWindow(target)
    finally:
        if attached:
            user32.AttachThreadInput(mine, theirs, False)
    return apps.isAppFocused()


def idle_seconds():
    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    last = LastInput(ctypes.sizeof(LastInput), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
    return ((ctypes.windll.kernel32.GetTickCount() - last.dwTime) & 0xFFFFFFFF) / 1000


def release_all():
    """Let go of whatever is down, also keys the macro doesn't keep track of."""
    from modules.controls import keyboard, mouse

    for key in ("w", "a", "s", "d", "e", "space", "shift", ",", "."):
        keyboard.keys.keyUp(key, _pause=False)
    mouse.mouseUp(pause=False)


def install(session):
    """Call before session.start(). Returns the guard, or None where it can't be used."""
    if sys.platform != "win32":
        return None
    from modules.controls import keyboard, mouse

    apps, user32 = session.apps, ctypes.windll.user32
    ours = {}

    def focused():
        # isAppFocused lists every process, which is too slow to ask before each key press
        front = user32.GetForegroundWindow()
        if not front:
            return False
        now = time.monotonic()
        known = ours.get(front)
        if known is None or now - known[1] > 5:
            known = ours[front] = (apps.isAppFocused(), now)
        return known[0]

    for module in (keyboard, mouse):
        gone = module.robloxWindowGone
        module.robloxWindowGone = lambda gone=gone: not focused() or gone()
    def nothing_in_the_way():
        # The macro closes Roblox to rejoin. Pausing then would stop the very thing that opens it again.
        return focused() or not apps._robloxWindows()

    guard = Guard(session, nothing_in_the_way, idle_seconds, lambda: bring_to_front(apps), release_all)
    session._guard = guard.watch
    open_app = apps.openApp
    session.apps = _Apps(apps, lambda name="Roblox": open_app(name) or bring_to_front(apps))
    return guard


class _Apps:
    """appManager, whose openApp also works from the background."""

    def __init__(self, apps, open_app):
        self._apps, self.openApp = apps, open_app

    def __getattr__(self, name):
        return getattr(self._apps, name)
