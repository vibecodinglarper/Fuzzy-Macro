"""The Windows side of rotate.py: processes, windows, logs and messages."""
import asyncio
import contextlib
import ctypes
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from calendar import timegm
from pathlib import Path

import psutil

from rotate import ConfigError, join_link

PLAYERS = ("robloxplayerbeta.exe", "windows10universal.exe")
JOIN = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\S*Z,.*?game_join_loadtime.*?\buserid:(\d+)", re.M)


def joins_in(text, since):
    """User ids of the joins in a Roblox player log at or after a moment, in order."""
    return [user for stamp, user in JOIN.findall(text) if timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%S")) >= int(since)]


def read_settings(folder, profile):
    """Settings of a profile as text. Only the few keys used here are looked at, and none are logged."""
    found = {}
    for name in ("settings.txt", "generalsettings.txt"):
        with contextlib.suppress(OSError):
            for line in (Path(folder) / "settings/profiles" / profile / name).read_text(encoding="utf-8").splitlines():
                key, separator, value = line.partition("=")
                if separator:
                    found[key.strip()] = value.strip().strip("'\"")
    return found


class WindowsPC:
    now, sleep = staticmethod(time.time), staticmethod(time.sleep)

    def __init__(self, config, state, stop, log):
        self.config, self.state_file, self.stop_file, self.log_file = config, state, stop, log
        self.python = config.get("python") or sys.executable
        self.roblox_logs = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roblox", "logs")
        self.fuzzy_log_file = None

    # Messages

    def say(self, text):
        line = time.strftime("[%Y-%m-%d %H:%M:%S] ") + text
        print(line, flush=True)
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def alert(self, account, text):
        """Log it, and send it to the account's own Discord webhook when it has one."""
        self.say("ALERT " + text)
        link = read_settings(account["folder"], account["profile"]).get("webhook_link", "")
        if not link.startswith("https://"):
            return
        request = urllib.request.Request(link, json.dumps({"content": "Rotation: " + text}).encode(),
                                         {"Content-Type": "application/json", "User-Agent": "fuzzy-rotation"})
        try:
            urllib.request.urlopen(request, timeout=15).close()
        except OSError as error:
            self.say(f"The Discord message could not be sent ({type(error).__name__}).")  # the error can hold the link

    def state(self, **values):
        self.state_file.write_text(json.dumps({"since": time.strftime("%Y-%m-%d %H:%M:%S"), **values}), encoding="utf-8")

    def stop_requested(self):
        return self.stop_file.exists()

    @contextlib.contextmanager
    def only_one(self):
        import msvcrt
        with open(self.state_file.with_suffix(".lock"), "w") as f:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise SystemExit("A rotation is already running.") from None
            yield

    # Checks

    def idle_seconds(self):
        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
        info = LastInput(cbSize=ctypes.sizeof(LastInput))
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000

    def folder_problems(self, account):
        folder, profile = Path(account["folder"]), account["profile"]
        if not (folder / "src/main.py").is_file():
            return [f"no Fuzzy in {folder}"]
        problems = []
        if not (folder / "settings/profiles" / profile).is_dir():
            problems.append(f"there is no profile {profile}")
        current = folder / "src/data/user/current_profile.txt"
        chosen = current.read_text(encoding="utf-8").strip() if current.is_file() else "none"
        if chosen != profile:
            problems.append(f"Fuzzy there is set to profile {chosen}, not {profile}")
        if not join_link(read_settings(folder, profile).get("private_server_link", "")):
            problems.append("no private server link")
        return problems

    # Roblox

    def _players(self):
        return [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in PLAYERS]

    def roblox_running(self):
        return bool(self._players())

    def close_roblox(self):
        players = self._players()
        for player in players:
            with contextlib.suppress(psutil.Error):
                player.kill()
        psutil.wait_procs(players, timeout=10)

    def _open(self, link):
        import winreg
        command = winreg.QueryValue(winreg.HKEY_CURRENT_USER, r"Software\Classes\roblox-player\shell\open\command")
        program = re.match(r'\s*"?(.+?\.exe)', command, re.IGNORECASE).group(1)
        subprocess.Popen([program, link], cwd=os.path.dirname(program), close_fds=True)

    def join(self, account):
        link = join_link(read_settings(account["folder"], account["profile"]).get("private_server_link", ""))
        if not link:
            raise ConfigError(f"{account['name']} has no private server link.")
        self._open(link)

    def joined_since(self, since):
        joined = []
        paths = []
        for path in glob.glob(os.path.join(self.roblox_logs, "*Player*_last.log")):
            with contextlib.suppress(OSError):
                if os.path.getmtime(path) >= since - 5:
                    paths.append((os.path.getctime(path), path))
        for _, path in sorted(paths):
            with contextlib.suppress(OSError), open(path, encoding="utf-8", errors="replace") as f:
                joined += joins_in(f.read(), since)
        return joined

    def switch_account(self, account, steps):
        """Click through Roblox's own account switcher. steps are the words to click, in order; {name} is the account."""
        if not steps:
            return False
        self._open("roblox://navigation/home")
        self.sleep(15)
        for step in steps:
            if not self._click_text(step.replace("{name}", account["name"])):
                self.say(f"Could not find '{step}' on Roblox's screen.")
                return False
            self.sleep(4)
        return True

    def _click_text(self, wanted, tries=5):
        result = subprocess.run([self.python, str(Path(__file__).with_name("click_text.py")), wanted, str(tries)],
                                capture_output=True, text=True, timeout=180)
        return result.returncode == 0

    # Fuzzy

    def _fuzzies(self):
        """main.py processes of any Fuzzy folder, without the ones they started themselves."""
        found = []
        for process in psutil.process_iter(["name"]):
            if not (process.info["name"] or "").lower().startswith("python"):
                continue
            with contextlib.suppress(psutil.Error):
                if any(os.path.basename(part).lower() == "main.py" for part in process.cmdline()[1:]) \
                        and (Path(process.cwd()) / "modules/macro").is_dir():
                    found.append(process)
        return found

    def fuzzy_running(self):
        return bool(self._fuzzies())

    def start_fuzzy(self, account):
        logs = self.log_file.parent / "logs"
        logs.mkdir(exist_ok=True)
        self.fuzzy_log_file = logs / f"{account['name']}-{time.strftime('%m%d-%H%M%S')}.log"
        for old in sorted(logs.glob("*.log"), key=os.path.getmtime)[:-40]:
            old.unlink()
        certificates = Path(self.python).parents[1] / "Lib/site-packages/certifi/cacert.pem"
        env = {**os.environ, "FUZZY_AUTOSTART": "1", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
        if certificates.is_file():
            env["SSL_CERT_FILE"] = str(certificates)
        with open(self.fuzzy_log_file, "wb") as out:
            subprocess.Popen([self.python, "-u", "main.py"], cwd=Path(account["folder"]) / "src", env=env, stdout=out,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        self.sleep(5)

    def fuzzy_log(self):
        return self.fuzzy_log_file.read_text(encoding="utf-8", errors="replace") if self.fuzzy_log_file else ""

    def fuzzy_silent_seconds(self):
        # the size, not the file's date: Windows can leave the date of an open file behind
        size = self.fuzzy_log_file.stat().st_size
        if getattr(self, "_seen", None) is None or self._seen[:2] != (self.fuzzy_log_file, size):
            self._seen = (self.fuzzy_log_file, size, time.time())
        return time.time() - self._seen[2]

    def stop_fuzzy(self):
        """Press Fuzzy's own Stop so it lets go of the keys and saves, then end its Python processes."""
        for process in self._fuzzies():
            with contextlib.suppress(psutil.Error):
                family = [process] + [p for p in process.children(recursive=True) if p.name().lower().startswith("python")]
                ports = [c.laddr.port for c in process.net_connections() if c.status == psutil.CONN_LISTEN and 8000 <= c.laddr.port < 8100]
                for port in ports:
                    with contextlib.suppress(Exception):
                        asyncio.run(self._press_stop(port))
                        break
                deadline = time.time() + 45  # the final report takes about 10 seconds
                while time.time() < deadline and process.is_running() and "Session Complete" not in self.fuzzy_log():
                    time.sleep(1)
                # only Python: the browser that shows Fuzzy's window can be the user's own Chrome
                for member in family:
                    with contextlib.suppress(psutil.Error):
                        member.kill()
                psutil.wait_procs(family, timeout=10)
        self._release_keys()
        self._close_fuzzy_windows()

    @staticmethod
    async def _press_stop(port):
        import aiohttp
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"ws://localhost:{port}/eel?page=index.html", max_msg_size=0) as ws:
                await ws.send_str(json.dumps({"call": 1.5, "name": "stop", "args": []}))
                while True:
                    message = await asyncio.wait_for(ws.receive(), 12)
                    if message.type != aiohttp.WSMsgType.TEXT or json.loads(message.data).get("return") == 1.5:
                        return

    @staticmethod
    def _release_keys():
        """Let go of what a killed macro may still hold: movement, camera and shift keys and the left mouse button."""
        for scan in (0x11, 0x1E, 0x1F, 0x20, 0x39, 0x2A, 0x33, 0x34, 0x12):  # w a s d space shift , . e
            ctypes.windll.user32.keybd_event(0, scan, 0x8 | 0x2, 0)
        ctypes.windll.user32.mouse_event(0x4, 0, 0, 0, 0)

    @staticmethod
    def _close_fuzzy_windows():
        """Close the app windows a killed Fuzzy leaves behind. A browser tab's title ends in the browser's name."""
        user32 = ctypes.windll.user32
        handler = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def visit(window, _):
            window = ctypes.c_void_p(window)
            title, kind = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(window, title, 64)
            user32.GetClassNameW(window, kind, 64)
            if title.value == "Fuzzy Macro" and kind.value.startswith("Chrome_WidgetWin"):
                user32.PostMessageW(window, 0x10, None, None)  # WM_CLOSE
            return True
        user32.EnumWindows(handler(visit), None)
