"""Opening the game for a script that the lab starts inside the checkout under test (working directory: its src/)."""
from __future__ import annotations

import json
import multiprocessing
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

BUSY, GAME_CLOSED, HALTED = 3, 4, 5


class NotReady(Exception):
    """The game can't be used now; `code` says why to the runner."""

    def __init__(self, code, why):
        super().__init__(why)
        self.code = code


@contextmanager
def open_session(hive=None, results=None, start=True):
    """The macro with Roblox in front and F3 armed, in a routeTools session. `start` False leaves Roblox as it is."""
    from modules.misc import appManager, settingsManager
    from modules.submacros import routeTools

    lock = routeTools.take_lock()
    if lock is None:
        raise NotReady(BUSY, "Another route tool is using Roblox.")
    manager = session = None
    try:
        if start and appManager.robloxWindowGone():
            raise NotReady(GAME_CLOSED, "Roblox isn't open.")
        manager = multiprocessing.Manager()
        options = SimpleNamespace(action="lab", mask=None, hive=hive)
        session = routeTools.Session(options, manager.Value("c", ""), Path(settingsManager.getProjectRoot()))
        if results:
            session.pictures = Path(results)
        if start:
            import focus

            session.lab_guard = focus.install(session)
        if start and not session.start():
            raise NotReady(HALTED, "Roblox couldn't be brought to the front.")
        yield session
    finally:
        if session:
            session.macro.keyboard.releaseMovement()
            session.run.value = 0
        if manager:
            manager.shutdown()
        lock.close()


class ItemBudget:
    """Stands in for macro.useItemInInventory: only the items and amounts the person agreed to, never anything else.

    What is used is kept in `folder`, so a job that was interrupted and starts over doesn't get its amount twice.
    """

    def __init__(self, use, allowed, folder):
        self._use, self._file, self.refused = use, Path(folder) / "spent.json", None
        self.spent = read_json(self._file) if self._file.is_file() else {}
        self.left = {name: count - self.spent.get(name, 0) for name, count in (allowed or {}).items()}

    def __call__(self, itemName=None, *args, **kwargs):
        if args or kwargs.get("x") is not None or self.left.get(itemName, 0) <= 0:
            self.refused = itemName or "an item by its place"
            print(f"REFUSED to use {self.refused}: not in the agreed amount", flush=True)
            return False
        # Counted before pressing, so that a crash can never lead to one more than agreed.
        self.left[itemName] -= 1
        self.spent[itemName] = self.spent.get(itemName, 0) + 1
        self._file.write_text(json.dumps(self.spent), encoding="utf-8")
        return self._use(itemName, **kwargs)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def put_source_first():
    """The checkout's own modules, not the lab folder's."""
    import os

    sys.path.insert(0, os.getcwd())
