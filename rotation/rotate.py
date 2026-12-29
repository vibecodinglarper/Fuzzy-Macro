"""Run Fuzzy Macro on one Bee Swarm account after another, and restart it when it freezes.

    python rotate.py check    look at the setup and say what is missing; starts nothing
    python rotate.py run      start; needs an idle PC with Roblox and Fuzzy closed
    python rotate.py stop     ask a running rotation to stop Fuzzy and end
    python rotate.py status   what it is doing now

One account plays at a time. Nothing is pressed in the game before Roblox's own log shows that the right account
joined, because every account has its own rules about which items may be used.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "rotation.json"
STATE = HERE / "state.json"
STOP = HERE / "stop.flag"
LOG = HERE / "rotation.log"

DEFAULTS = {
    "freeze_minutes": 25,       # a healthy log was silent for up to 10.4 minutes during a gather
    "join_seconds": 180,
    "restarts_per_account": 2,  # restarts allowed within restart_window_minutes, then the account is set aside
    "restart_window_minutes": 120,
    "idle_minutes": 5,          # nobody may have touched the PC for this long before a run starts
}
SELF_STOPPED = re.compile(r"Macro stopped after (?:Roblox closed \d+ times|\d+ rapid crashes)")
USER_STOPPED = re.compile(r"Macro Stopped - Fuzzy Macro")


class ConfigError(Exception):
    pass


class WrongAccount(Exception):
    pass


class StartFailed(Exception):
    pass


def load_config(path=CONFIG):
    try:
        config = {**DEFAULTS, **json.loads(Path(path).read_text(encoding="utf-8"))}
    except FileNotFoundError:
        raise ConfigError(f"{path} is missing. Copy rotation.example.json and fill it in.") from None
    except ValueError as error:
        raise ConfigError(f"{path} is not valid JSON: {error}") from None
    accounts = config.get("accounts")
    if not accounts:
        raise ConfigError("No accounts are listed.")
    for account in accounts:
        for key in ("name", "user_id", "folder", "profile"):
            if not account.get(key):
                raise ConfigError(f"Account {account.get('name', '?')}: {key} is missing.")
        account["user_id"] = str(account["user_id"])
        if len(accounts) > 1 and not account.get("hours", 0) > 0:
            raise ConfigError(f"Account {account['name']}: hours must be above 0 when accounts take turns.")
    for key in ("name", "user_id", "folder"):
        values = [str(account[key]).replace("/", "\\").rstrip("\\").lower() for account in accounts]
        if len(set(values)) < len(values):
            raise ConfigError(f"Two accounts share the same {key}. Each needs its own.")
    return config


def join_link(link, place_id="1537690962"):
    """The roblox:// link for a private server link, or None. Same rules as Fuzzy's own rejoin."""
    from urllib.parse import parse_qs, urlparse
    parsed = urlparse(link)
    query = {key.lower(): values[0] for key, values in parse_qs(parsed.query).items()}
    if "code" in query:
        return f"roblox://navigation/share_links?code={query['code']}&type={query.get('type', 'Server')}"
    for key in ("privateserverlinkcode", "privateserverlink", "linkcode"):
        if key in query:
            return f"roblox://placeID={place_id}&linkCode={query[key]}"
    return None


class Rotation:
    """Decides what happens. pc does it: see windows_pc.WindowsPC, and the fake one in tests/test_rotation.py."""

    def __init__(self, config, pc):
        self.config, self.pc = config, pc
        self.restarts = {}      # account name -> times of its restarts
        self.set_aside = set()  # accounts that kept failing
        self.signed_in = None   # user id of the last join that was seen

    def problems(self):
        """Why a run can't start now, as a list of sentences."""
        found = []
        for account in self.config["accounts"]:
            found += [f"{account['name']}: {problem}" for problem in self.pc.folder_problems(account)]
        if len(self.config["accounts"]) > 1 and not self.config.get("switch_steps"):
            found.append("Switching accounts isn't set up yet (switch_steps is empty).")
        if self.pc.fuzzy_running():
            found.append("Fuzzy is already running.")
        if self.pc.roblox_running():
            found.append("Roblox is open. Somebody may be playing.")
        idle = self.pc.idle_seconds()
        if idle < self.config["idle_minutes"] * 60:
            found.append(f"The PC was used {idle:.0f} seconds ago. It must be idle for {self.config['idle_minutes']} minutes.")
        return found

    def run(self):
        """Take turns until asked to stop. Returns why it ended."""
        accounts = self.config["accounts"]
        turn = 0
        while True:
            left = [account for account in accounts if account["name"] not in self.set_aside]
            if not left:
                self.pc.alert(accounts[0], "Every account kept failing, so the rotation has ended. Nothing is running.")
                return "all failed"
            account = accounts[turn % len(accounts)]
            turn += 1
            if account["name"] in self.set_aside:
                continue
            try:
                # the last one left plays on without breaks
                result = self.play(account, 0 if len(left) == 1 else account.get("hours", 0) * 3600)
            finally:
                self.pc.stop_fuzzy()  # also after an error or Ctrl+C: never leave keys being pressed unwatched
            if result in ("asked", "user", "wrong account"):
                return result
            self.pc.close_roblox()

    def play(self, account, seconds):
        """One turn. Returns 'turn over', 'set aside', 'asked', 'user' or 'wrong account'."""
        ends = self.pc.now() + seconds if seconds else None
        while True:
            try:
                started = self.start(account)
                result = self.watch(account, started, ends)
            except WrongAccount as error:
                self.pc.stop_fuzzy()
                self.pc.close_roblox()
                self.pc.alert(account, f"Stopped: {error} Nothing runs until somebody has looked at it.")
                return "wrong account"
            except StartFailed as error:
                result = str(error)
            if result == "user":
                self.pc.alert(account, f"{account['name']}: Fuzzy was stopped by hand, so the rotation has ended too.")
            if result in ("turn over", "asked", "user"):
                return result
            self.pc.stop_fuzzy()
            self.pc.close_roblox()
            if not self.may_restart(account):
                self.set_aside.add(account["name"])
                self.pc.alert(account, f"{account['name']} is set aside after repeated trouble. Last: {result}")
                return "set aside"
            self.pc.say(f"{account['name']}: {result} Restarting.")

    def may_restart(self, account):
        now = self.pc.now()
        recent = [t for t in self.restarts.get(account["name"], []) if now - t < self.config["restart_window_minutes"] * 60]
        if len(recent) >= self.config["restarts_per_account"]:
            return False
        self.restarts[account["name"]] = recent + [now]
        return True

    def start(self, account):
        """Join with the right account, then start Fuzzy. Returns when the join began."""
        self.pc.say(f"{account['name']}: starting")
        self.pc.state(account=account["name"], doing="joining")
        self.pc.close_roblox()
        if len(self.config["accounts"]) > 1 and self.signed_in != account["user_id"]:
            if not self.pc.switch_account(account, self.config.get("switch_steps") or []):
                raise StartFailed("Roblox's account switcher could not be used.")
        began = self.pc.now()
        self.pc.join(account)
        while self.pc.now() - began < self.config["join_seconds"]:
            if self.pc.stop_requested():
                return began  # watch sees the same request at once, before Fuzzy starts
            joined = self.pc.joined_since(began)
            if joined:
                self.check_account(account, joined)
                self.pc.start_fuzzy(account)
                self.pc.state(account=account["name"], doing="playing")
                self.pc.say(f"{account['name']}: the right account joined, Fuzzy started")
                return began
            self.pc.sleep(2)
        raise StartFailed(f"No join after {self.config['join_seconds']} seconds.")

    def check_account(self, account, joined):
        self.signed_in = joined[-1]
        wrong = [user for user in joined if user != account["user_id"]]
        if wrong:
            names = {a["user_id"]: a["name"] for a in self.config["accounts"]}
            raise WrongAccount(f"{names.get(wrong[0], 'account ' + wrong[0])} joined instead of {account['name']}.")

    def watch(self, account, began, ends):
        """Returns 'turn over', 'asked', 'user', or a sentence saying what went wrong."""
        while True:
            if self.pc.stop_requested():
                return "asked"
            self.check_account(account, self.pc.joined_since(began) or [account["user_id"]])
            text = self.pc.fuzzy_log()
            if SELF_STOPPED.search(text):
                return "Fuzzy gave up by itself."
            if USER_STOPPED.search(text):
                return "user"
            if not self.pc.fuzzy_running():
                return "Fuzzy closed unexpectedly."
            silent = self.pc.fuzzy_silent_seconds()
            if silent > self.config["freeze_minutes"] * 60:
                return f"Fuzzy's log was silent for {silent / 60:.0f} minutes."
            if ends and self.pc.now() >= ends:
                return "turn over"
            self.pc.sleep(10)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "run", "stop", "status"])
    command = parser.parse_args().command
    if command == "stop":
        STOP.touch()
        print("Asked it to stop. It checks every 10 seconds; 'status' shows when it has ended.")
        return 0
    if command == "status":
        print(STATE.read_text(encoding="utf-8") if STATE.exists() else "Never ran.")
        return 0
    from windows_pc import WindowsPC
    try:
        config = load_config()
    except ConfigError as error:
        print(error)
        return 2
    pc = WindowsPC(config, state=STATE, stop=STOP, log=LOG)
    rotation = Rotation(config, pc)
    problems = rotation.problems()
    for problem in problems:
        print("-", problem)
    if command == "check" or problems:
        print("Not ready." if problems else "Ready.")
        return 1 if problems else 0
    with pc.only_one():
        STOP.unlink(missing_ok=True)
        ended = "error"
        try:
            ended = rotation.run()
        finally:
            pc.say(f"Ended: {ended}")
            pc.state(account=None, doing=f"ended: {ended}", at=time.strftime("%Y-%m-%d %H:%M:%S"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
