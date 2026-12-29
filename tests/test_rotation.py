import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rotation"))
import click_text  # noqa: E402
import rotate  # noqa: E402
from windows_pc import joins_in, read_settings  # noqa: E402

A = {"name": "A", "user_id": "1", "folder": "a", "profile": "a", "hours": 2}
B = {"name": "B", "user_id": "2", "folder": "b", "profile": "b", "hours": 1}


class FakePC:
    """Time only moves when something sleeps. script maps the nth start of Fuzzy to what goes wrong with it."""

    def __init__(self, script=None, stop_at=20 * 3600):
        self.time, self.script, self.stop_at = 1000.0, script or {}, stop_at
        self.app = "1"              # account signed in to the Roblox app
        self.playing = self.roblox = None
        self.starts, self.alerts, self.said, self.joins, self.switches = [], [], [], [], []
        self.used, self.no_join, self.switch_works, self.problem = 9999, False, True, []

    def now(self): return self.time
    def sleep(self, seconds): self.time += seconds
    def say(self, text): self.said.append(text)
    def alert(self, account, text): self.alerts.append(text)
    def state(self, **values): self.last_state = values
    def stop_requested(self): return self.time >= self.stop_at
    def idle_seconds(self): return self.used
    def folder_problems(self, account): return self.problem
    def roblox_running(self): return self.roblox is not None
    def close_roblox(self): self.roblox = None

    def switch_account(self, account, steps):
        self.switches.append(account["name"])
        if self.switch_works is True:
            self.app = account["user_id"]
        return bool(self.switch_works)

    def join(self, account):
        self.roblox = self.app
        if not self.no_join:
            self.joins.append((self.time + 6, self.app))

    def joined_since(self, since): return [user for t, user in self.joins if since <= t <= self.time]

    def start_fuzzy(self, account):
        assert self.playing is None, "two copies of Fuzzy at once"
        assert self.roblox == account["user_id"], "Fuzzy started on the wrong account"
        self.playing = (account["name"], self.time, self.script.get(len(self.starts), (None, 0)))
        self.starts.append(account["name"])

    def stop_fuzzy(self): self.playing = None

    def _trouble(self, kind):
        return self.playing and self.playing[2][0] == kind and self.time - self.playing[1] >= self.playing[2][1]

    def fuzzy_running(self): return self.playing is not None and not self._trouble("died")
    def fuzzy_silent_seconds(self): return self.time - self.playing[1] - self.playing[2][1] if self._trouble("froze") else 600

    def fuzzy_log(self):
        if self._trouble("gave up"):
            return "Macro stopped after Roblox closed 4 times in a row. Check that Roblox opens"
        if self._trouble("other account joins") and self.joins[-1][1] != "9":
            self.joins.append((self.time, "9"))
        return "Macro Stopped - Fuzzy Macro" if self._trouble("user") else "[13:03:05] macro Converting"


def rotation(pc, *accounts, **settings):
    return rotate.Rotation({**rotate.DEFAULTS, "switch_steps": ["{name}"], "accounts": list(accounts), **settings}, pc)


def test_accounts_take_turns():
    pc = FakePC(stop_at=1000 + 6 * 3600)
    assert rotation(pc, A, B).run() == "asked"
    assert pc.starts == ["A", "B", "A", "B"]
    assert pc.playing is None and pc.alerts == []


def test_one_account_plays_without_breaks_and_never_switches():
    pc = FakePC()
    assert rotation(pc, A).run() == "asked"
    assert pc.starts == ["A"] and pc.switches == []


@pytest.mark.parametrize("kind", ["froze", "died", "gave up"])
def test_trouble_restarts_fuzzy(kind):
    pc = FakePC({0: (kind, 3600)})
    assert rotation(pc, A).run() == "asked"
    assert pc.starts == ["A", "A"] and pc.alerts == []


def test_ten_quiet_minutes_are_no_freeze():
    pc = FakePC()  # its log is always 600 seconds old
    rotation(pc, A).run()
    assert pc.starts == ["A"]


def test_account_that_keeps_failing_is_set_aside_and_the_other_plays_on():
    pc = FakePC({n: ("died", 60) for n in range(3)})
    assert rotation(pc, A, B).run() == "asked"
    assert pc.starts == ["A", "A", "A", "B"]
    assert len(pc.alerts) == 1 and "A is set aside" in pc.alerts[0]


def test_ends_when_every_account_keeps_failing():
    pc = FakePC({n: ("died", 60) for n in range(99)})
    assert rotation(pc, A, B).run() == "all failed"
    assert pc.starts == ["A"] * 3 + ["B"] * 3 and pc.playing is None and pc.roblox is None


def test_failures_far_apart_never_set_an_account_aside():
    pc = FakePC({n: ("died", 3 * 3600) for n in range(99)})
    assert rotation(pc, A).run() == "asked"
    assert len(pc.starts) > 5 and pc.alerts == []


def test_wrong_account_never_gets_fuzzy():
    pc = FakePC()
    pc.app = "2"
    assert rotation(pc, A).run() == "wrong account"
    assert pc.starts == [] and pc.roblox is None and "B" not in pc.alerts[0] and len(pc.alerts) == 1


def test_switcher_that_picks_the_wrong_account_stops_everything():
    pc = FakePC()
    pc.switch_works = "says yes, does nothing"
    assert rotation(pc, A, B).run() == "wrong account"
    assert pc.starts == ["A"] and "A joined instead of B" in pc.alerts[0]


def test_another_account_joining_later_stops_everything():
    pc = FakePC({0: ("other account joins", 1800)})
    assert rotation(pc, A).run() == "wrong account"
    assert pc.playing is None and pc.roblox is None


def test_stopping_by_hand_ends_the_rotation():
    pc = FakePC({0: ("user", 600)})
    assert rotation(pc, A, B).run() == "user"
    assert pc.starts == ["A"] and "by hand" in pc.alerts[0]


def test_no_join_is_retried_then_set_aside():
    pc = FakePC()
    pc.no_join = True
    assert rotation(pc, A).run() == "all failed"
    assert pc.starts == []


def test_stop_while_joining_starts_nothing():
    pc = FakePC(stop_at=1002)
    pc.no_join = True
    assert rotation(pc, A).run() == "asked"
    assert pc.starts == []


def test_an_error_still_stops_fuzzy():
    pc = FakePC()
    pc.fuzzy_silent_seconds = lambda: 1 / 0
    with pytest.raises(ZeroDivisionError):
        rotation(pc, A).run()
    assert pc.starts == ["A"] and pc.playing is None


def test_will_not_start_while_somebody_uses_the_pc():
    pc = FakePC()
    assert rotation(pc, A).problems() == []
    pc.roblox, pc.used = "1", 3
    assert len(rotation(pc, A).problems()) == 2
    assert any("Switching" in p for p in rotation(pc, A, B, switch_steps=[]).problems())


def test_config_mistakes(tmp_path):
    def load(*accounts):
        path = tmp_path / "rotation.json"
        path.write_text(json.dumps({"accounts": accounts}))
        return rotate.load_config(path)
    assert load({**A, "user_id": 1})["accounts"][0]["user_id"] == "1"
    for bad in ([], [{**A, "user_id": None}], [A, {**B, "folder": "A/"}], [A, {**B, "hours": 0}]):
        with pytest.raises(rotate.ConfigError):
            load(*bad)


def test_join_links():
    assert rotate.join_link("https://www.roblox.com/share?code=abc&type=Server") == "roblox://navigation/share_links?code=abc&type=Server"
    assert rotate.join_link("https://www.roblox.com/games/1537690962/x?privateServerLinkCode=77") == "roblox://placeID=1537690962&linkCode=77"
    assert rotate.join_link("") is None


def test_joins_are_read_from_the_roblox_log():
    line = "2026-12-29T10:22:{}Z,1.0,69bc,6 [FLog::GameJoinLoadTime] Report game_join_loadtime: placeid:1537690962, sid:9b, userid:{}, x:1\n"
    text = "rbxuid=5\n" + line.format("25.085", 391) + line.format("40.100", 721)
    from calendar import timegm
    assert joins_in(text, timegm((2026, 12, 29, 10, 22, 0))) == ["391", "721"]
    assert joins_in(text, timegm((2026, 12, 29, 10, 22, 30))) == ["721"]


def test_settings_keep_links_whole(tmp_path):
    folder = tmp_path / "settings/profiles/a"
    folder.mkdir(parents=True)
    (folder / "generalsettings.txt").write_text("private_server_link=https://x/share?code=abc&type=Server\n")
    assert read_settings(tmp_path, "a")["private_server_link"] == "https://x/share?code=abc&type=Server"


def test_words_to_click_must_stand_in_one_place():
    box = [(10, 20), (30, 20), (30, 40), (10, 40)]
    assert click_text.find("Switch Accounts", [(box, ("switch accounts", 0.9)), (box, ("Home", 0.9))]) == (20, 30)
    assert click_text.find("8udx", [(box, ("@8udx", 0.9))]) == (20, 30)
    assert click_text.find("8udx", [(box, ("8udx", 0.9)), (box, ("@8udx", 0.9))]) is None
