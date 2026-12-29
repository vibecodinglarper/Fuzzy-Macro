"""click_text.py WORDS TRIES: click words in the Roblox window. Exit code 0 when they were found.

A process of its own, so Fuzzy's text reader isn't kept in memory for hours.
"""
import os
import sys
import time

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")


def clean(text):
    return "".join(text.lower().split())


def find(wanted, results):
    """Centre of the one result with these words. None when they are missing or stand in several places."""
    hits = [box for box, (text, *_) in results if clean(text).lstrip("@") == clean(wanted)]
    if len(hits) != 1:
        return None
    xs, ys = [point[0] for point in hits[0]], [point[1] for point in hits[0]]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def main():
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    os.chdir(SRC)
    sys.path.insert(0, SRC)
    import mss
    from PIL import Image
    from modules.misc import appManager
    from modules.screen import ocr
    wanted, tries = sys.argv[1], int(sys.argv[2])
    for _ in range(tries):
        window = appManager.mainRobloxWindowWin()
        if window and appManager.openAppWin():
            x, y, w, h = appManager._clientBounds(window)
            with mss.mss() as screen:
                grab = screen.grab({"left": x, "top": y, "width": w, "height": h})
            spot = find(wanted, ocr.ocrRead(Image.frombytes("RGB", grab.size, grab.rgb)))
            if spot:
                ctypes.windll.user32.SetCursorPos(int(x + spot[0]), int(y + spot[1]))
                time.sleep(0.2)
                for flag in (0x2, 0x4):
                    ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
                    time.sleep(0.08)
                return 0
        time.sleep(2)
    return 1


if __name__ == "__main__":
    sys.exit(main())
