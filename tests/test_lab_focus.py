"""The lab's guard against other windows, with a fake clock and window."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.append(str(Path(__file__).resolve().parents[1] / "lab"))
import focus  # noqa: E402
import game  # noqa: E402

from lab import gathering  # noqa: E402


class Desk:
    """Another window is in front from `at` on, and its owner types until `busy_until`."""

    def __init__(self, at=1.0, busy_until=5.0, returns=True):
        self.now, self.front, self.at, self.busy, self.returns, self.log = 0.0, True, at, busy_until, returns, []
        self.run = SimpleNamespace(value=focus.RUNNING)
        session = SimpleNamespace(run=self.run, stop=self.stop)
        self.guard = focus.Guard(session, self.focused, lambda: max(0, self.now - self.busy), self.bring, lambda: self.log.append("release"),
                                 clock=lambda: self.now, sleep=self.sleep)

    def stop(self, why):
        self.run.value = 0
        self.log.append(why)

    def focused(self):
        if self.at is not None and self.now >= self.at:
            self.front, self.at = False, None
        return self.front

    def bring(self):
        self.log.append(round(self.now, 1))
        self.front = self.returns

    def sleep(self, seconds):
        assert self.front or self.run.value != focus.RUNNING or self.at is None
        self.now += seconds
        if self.now > 2000 or (self.front and self.now > 20):
            self.run.value = 0


def test_it_waits_for_quiet_then_goes_on():
    desk = Desk()
    desk.guard.watch()
    assert desk.log[0] == "release" and 7.0 <= desk.log[1] <= 7.5 and len(desk.log) == 2
    assert desk.guard.losses == 1 and 5.5 < desk.guard.away < 7.5


def test_a_window_that_stays_ends_the_run():
    desk = Desk(returns=False)
    desk.guard.watch()
    assert desk.log[-1] == "another window kept the front" and desk.now < focus.GIVE_UP + 5


def test_a_disturbed_attempt_is_no_result(tmp_path):
    macro = SimpleNamespace(setdat={}, useItemInInventory=None, keyboard=SimpleNamespace(releaseMovement=lambda: None))
    attempts = game.Attempts(SimpleNamespace(macro=macro, run=SimpleNamespace(value=2), picture=lambda name: None), tmp_path, "reset")
    attempts.guard = SimpleNamespace(losses=0)

    def reset():
        attempts.guard.losses += 1
        return False, 3, ""
    attempts.reset = reset
    row = attempts.run(1)
    assert (row["outcome"], row["would_be"]) == (game.DISTURBED, game.FAIL)


def test_a_long_interruption_spoils_a_gather():
    row = {"gathered": True, "stopped": False, "measured": {"value_per_min": 1}, "seconds": 240}
    assert gathering.usable(row) and gathering.usable({**row, "away": 5}) and not gathering.usable({**row, "away": 30})


def test_closing_roblox_to_rejoin_is_no_interruption(monkeypatch):
    front, windows = [True], [["roblox"]]
    modules = SimpleNamespace(robloxWindowGone=lambda: False)
    monkeypatch.setattr(focus.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "modules.controls", SimpleNamespace(keyboard=modules, mouse=SimpleNamespace(robloxWindowGone=lambda: False)))
    monkeypatch.setattr(focus.ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(GetForegroundWindow=lambda: 1 if front[0] else 2)), raising=False)
    apps = SimpleNamespace(isAppFocused=lambda: front[0], openApp=lambda name: False, _robloxWindows=lambda: windows[0])
    guard = focus.install(SimpleNamespace(apps=apps, run=SimpleNamespace(value=focus.RUNNING)))
    assert guard.focused()
    front[0] = False
    assert not guard.focused()  # another window is over Roblox
    windows[0] = []
    assert guard.focused() and modules.robloxWindowGone()  # Roblox is closed: go on, but press nothing
