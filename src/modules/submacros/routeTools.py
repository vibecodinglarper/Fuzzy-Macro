"""Put the player where a mask route starts, or try out a mask route in game. See paths/masks/RECORDING.md.

Run from src/, with the macro stopped and Roblox open:
  python -m modules.submacros.routeTools start demon       walk to where this mask's route starts, to record it
  python -m modules.submacros.routeTools cannon            walk to the red cannon, where most of them start
  python -m modules.submacros.routeTools replay demon      replay the route and read the shop; never clicks Equip
  python -m modules.submacros.routeTools swap demon        what the macro does before a gather, Equip click included
Options: --take N replays paths/masks/takes/<mask>-N.py; --hive N if the hive isn't the one in the settings;
--save-page keeps the text of the shop page for the tests; --from-slot N, with a start left of the hives, first walks
over to slot N, to check that the start is the same place from there.

These take over the keyboard and mouse. F3, or any other window coming to the front, stops them.
Pictures go to logs/routes/<action>-<mask>/. Only one can run at a time on a PC.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import socket
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

LOCK_PORT = 47813  # held while a tool drives Roblox; the system frees it even after a crash
FOCUS_WAIT = 120  # seconds for the person to click into Roblox
PAGE_AREA = (0.05, 0.95)  # share of the window height: the honey total is above, notices naming other players below


def take_lock(port=LOCK_PORT):
    """A bound socket, or None while another run holds it."""
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", port))
        lock.listen(1)
    except OSError:
        lock.close()
        return None
    return lock


def parse_args(argv):
    from modules.macro.masks import HIVE_STARTS
    from modules.misc.mask_choice import MASKS

    parser = argparse.ArgumentParser(prog="routeTools", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("cannon", "start", "replay", "swap"))
    parser.add_argument("mask", nargs="?", choices=MASKS)
    parser.add_argument("--take", type=int)
    parser.add_argument("--hive", type=int, choices=range(1, 7))
    parser.add_argument("--save-page", action="store_true")
    parser.add_argument("--from-slot", type=int, choices=range(1, 7))
    args = parser.parse_args(argv)
    if args.action != "cannon" and args.mask is None:
        parser.error(f"{args.action} needs a mask")
    if args.action != "replay" and (args.take is not None or args.save_page):
        parser.error("--take and --save-page only go with replay")
    if args.from_slot and (args.action != "start" or args.mask not in HIVE_STARTS):
        parser.error("--from-slot only goes with start, for a route that starts left of the hives")
    return args


def page_texts(lines, height):
    """The page's text without the honey total at the top or the notices about other players at the bottom."""
    top, bottom = (height * share for share in PAGE_AREA)
    return [line[1][0] for line in lines if len(line) > 1 and top <= line[0][0][1] < bottom]


class _Log:
    def webhook(self, title, text="", *args, **kwargs):
        print(time.strftime("[%H:%M:%S]"), title, text, flush=True)

    def __getattr__(self, _name):
        return lambda *args, **kwargs: None


class Session:
    def __init__(self, args, status, root):
        import multiprocessing

        import modules.macro as macro_module
        from modules.misc import appManager

        self.args, self.root, self.apps = args, root, appManager
        self.run = multiprocessing.Value("i", 2)
        self.macro = macro_module.macro(status, queue.Queue(), multiprocessing.Value("i", 0), self.run, multiprocessing.Value("i", 0))
        self.macro.logger = _Log()
        self.macro.location = "collect"  # unknown, so that travelling resets first
        if args.hive:
            self.macro.setdat["hive_number"] = args.hive
        self.pictures = root / "logs" / "routes" / "-".join(filter(None, (args.action, args.mask)))
        shutil.rmtree(self.pictures, ignore_errors=True)
        self.pictures.mkdir(parents=True)

    def stop(self, why):
        if self.run.value:
            self.run.value = 0
            print(f"STOPPED: {why}", flush=True)

    def start(self):
        """Roblox in front, with F3 and the focus guard armed."""
        from modules.submacros.routeRecorder import beep
        from pynput import keyboard

        # Windows often refuses to bring a window to the front while another one is in use, so ask with a beep.
        for second in range(FOCUS_WAIT):
            if self.apps.isAppFocused() or self.apps.openApp("Roblox"):
                break
            if second % 10 == 2:
                print("Click into Roblox to start.", flush=True)
                beep((1000, 200))
            time.sleep(1)
        else:
            print("Roblox could not be brought to the front. Nothing was pressed.")
            return False
        keyboard.Listener(on_press=lambda key: self.stop("F3") if key == keyboard.Key.f3 else None, daemon=True).start()
        threading.Thread(target=self._guard, daemon=True).start()
        time.sleep(1)
        self.macro.robloxWindow.setRobloxWindowBounds()
        return bool(self.run.value)

    def _guard(self):
        misses = 0
        while self.run.value:
            misses = 0 if self.apps.isAppFocused() else misses + 1
            if misses >= 2:
                self.stop("another window came to the front")
            time.sleep(0.05)

    def picture(self, name):
        from modules.screen.screenshot import mssScreenshot

        window = self.macro.robloxWindow
        if self.run.value and self.apps.isAppFocused():  # never a picture of another window
            image = mssScreenshot(window.mx, window.my, window.mw, window.mh).convert("RGB")
            image.save(self.pictures / f"{name}.jpg", quality=85)
            return image
        return None

    @contextmanager
    def film(self, name="route"):
        done, start = threading.Event(), time.time()

        def shoot():
            while not done.is_set() and self.run.value:
                self.picture(f"{name}-{time.time() - start:04.1f}s")
                done.wait(0.4)

        camera = threading.Thread(target=shoot, daemon=True)
        camera.start()
        try:
            yield
        finally:
            done.set()
            camera.join(3)

    def to_cannon(self):
        return self._arrive(self.macro.travelViaCannon("Route"), "cannon")

    def to_start(self, mask):
        return self._arrive(self.macro.travelToMaskRoute(mask), "start")

    def _arrive(self, ready, name):
        if ready and self.run.value:
            self.macro._waitForHasteToEnd()
        self.macro.keyboard.releaseMovement()
        self.picture(name)
        return bool(ready and self.run.value)

    def cannon(self):
        return self._hand_over(self.to_cannon(), "at the red cannon")

    def start_route(self):
        from modules.macro import masks

        macro, slot = self.macro, self.args.from_slot
        if slot:
            if not macro.reset(convert=False) or not macro.cannonFromHive:
                print("NOT IN PLACE: the hive wasn't found")
                return 1
            macro.keyboard.tileWalk("w", 1)
            slots = slot - int(macro.setdat["hive_number"])
            macro.walkHiveSlots("a" if slots > 0 else "d", abs(slots))
            macro.keyboard.tileWalk("s", 1)  # as far forward as a reset leaves the player
            self.picture("slot")
            macro.setdat["hive_number"] = slot
            masks.ATTEMPTS = 1  # a second try would start from the real hive
        with self.film("way"):
            ready = self.to_start(self.args.mask)
        return self._hand_over(ready, f"for the {self.args.mask.title()} Mask route")

    def _hand_over(self, ready, where):
        from modules.submacros.routeRecorder import beep

        if not ready:
            print("NOT IN PLACE")
            return 1
        beep((700, 150), (900, 150), (1100, 150))
        print(f"IN PLACE {where}. Nothing is being controlled any more.", flush=True)
        time.sleep(0.8)
        return 0

    def replay(self):
        import modules.screen.ocr as ocr
        from modules.misc import mask_choice

        args = self.args
        route = f"masks/takes/{args.mask}-{args.take}" if args.take else f"masks/{args.mask}"
        if not (self.root / "paths" / f"{route}.py").is_file():
            print(f"There is no paths/{route}.py")
            return 1
        with self.film("way"):
            ready = self.to_start(args.mask)
        if not ready:
            return 1
        self.macro.missingRouteItem = None
        with self.film():
            self.macro.runPath(route)
        if self.macro.missingRouteItem:
            print("MISSING from the inventory:", self.macro.missingRouteItem)
        print("Prompt at the end:", repr(self.macro.getTextBesideE()), flush=True)
        self.macro._openMaskShop()
        time.sleep(1.5)
        page = self.picture("shop")
        if page is None:
            return 1
        lines = ocr.ocrRead(page)
        texts = page_texts(lines, page.height)
        state, _ = mask_choice.read_shop(lines, args.mask)
        print("Page text:", texts)
        print("SHOP:", state, flush=True)
        if args.save_page and state != mask_choice.UNKNOWN:
            target = self.root / "tests" / "mask_pages" / f"{args.mask}.json"
            target.write_text(json.dumps(texts, indent=1) + "\n", encoding="utf-8")
            print("Saved", target)
        self.macro._leaveMaskShop()
        return 0 if state != mask_choice.UNKNOWN else 1

    def swap(self):
        mask = self.args.mask
        self.macro.setdat.update(mask_auto_equip=True, mask_blue_fields=mask, mask_red_fields=mask, mask_white_fields=mask)
        read, reads = self.macro._readMaskShop, []

        def read_and_show(wanted):
            reads.append(wanted)
            self.picture(f"read-{len(reads)}")
            result = read(wanted)
            print("Shop read:", result[0], flush=True)
            return result

        run_path, trips = self.macro.runPath, []

        def run_and_film(name, *args, **kwargs):
            if not name.startswith("masks/"):
                return run_path(name, *args, **kwargs)
            trips.append(name)
            with self.film(f"trip{len(trips)}"):
                return run_path(name, *args, **kwargs)

        self.macro.runPath = run_and_film
        self.macro._readMaskShop = read_and_show
        worn = self.macro.ensureMask("pine tree")
        print("SWAP:", "the mask is on" if worn else "the mask is NOT known to be on", flush=True)
        return 0 if worn else 1


def main(argv):
    args = parse_args(argv)
    lock = take_lock()
    if lock is None:
        print("Another route tool is driving Roblox on this PC. Wait for it to finish.")
        return 3
    import multiprocessing

    from modules.misc import settingsManager

    manager = multiprocessing.Manager()
    try:
        session = Session(args, manager.Value("c", ""), Path(settingsManager.getProjectRoot()))
        if not session.start():
            return 1
        try:
            return getattr(session, "start_route" if args.action == "start" else args.action)()
        finally:
            session.macro.keyboard.releaseMovement()
            session.run.value = 0
    finally:
        manager.shutdown()
        lock.close()


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)  # the macro's helper threads would keep the process open
