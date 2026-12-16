"""Climb onto the Gummy Bee, the purple cube floating over its claim pad.

Gumdrops only open Gummy Bear's lair from on top of it. A flight from the cannon lands a few studs to either side,
so the last bit is steered by where the cube is on screen: the player is always in the middle.
"""
import cv2
import numpy as np

from modules.controls.sleep import is_stopped, pause_aware_time as time
from modules.screen.screenshot import mssScreenshotNP

PURPLE = (135, 60, 90), (158, 200, 235)
TEAL = (78, 130, 130), (92, 255, 255)
TRIES = 6
CUBE_STUDS = 3.4
CENTERED = 0.6  # studs
MAX_STEP = 4.0  # studs sideways at once; the pad is only about 12 wide
ON_TOP = 0.53, 1.7  # the cube is at least this far down the screen, and within this many studs sideways
JUMP_WALK = 0.42  # seconds of walking in the jump
# Where the cube is on screen when that jump lands on it: 4 of 4 from 0.36-0.37, none from 0.40 (too far) or under 0.35.
JUMP_HEIGHT, HEIGHT_SLACK = 0.365, 0.012
STUDS_PER_HEIGHT = 60  # roughly, walking towards the cube or away from it
LOOKS = 12  # per jump


def find_cube(image):
    """(x, y, width) of the cube in a BGR picture, in pixels, or None."""
    height, width = image.shape[:2]
    scale = height / 1080
    top, bottom = int(height * 0.12), int(height * 0.84)  # without the menus, whose icons are purple and teal too
    left = int(width * 0.17)
    hsv = cv2.cvtColor(image[top:bottom, left:], cv2.COLOR_BGR2HSV)
    reach = np.ones((max(3, int(25 * scale)),) * 2, np.uint8)
    # Bees are purple as well; the cube is purple next to teal.
    purple = cv2.bitwise_and(cv2.inRange(hsv, *PURPLE), cv2.dilate(cv2.inRange(hsv, *TEAL), reach))
    close = np.ones((max(3, int(15 * scale)),) * 2, np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.morphologyEx(purple, cv2.MORPH_CLOSE, close))
    if count < 2:
        return None
    x, y, w, h, area = max(stats[1:], key=lambda row: row[4])
    if area < 2500 * scale * scale or not 0.4 < w / h < 2.5:
        return None
    return float(left + x + w / 2), float(top + y + h / 2), float(w)


def on_top(macro):
    """The cube shows under the player from on top of it (0.61 down the screen), and over the player from the pad (0.40).
    Looked at twice, as it passes by in a jump as well. The game only asks for gumdrops in words on a first visit."""
    for look in range(2):
        if look:
            time.sleep(0.4)
        seen = _look(macro)
        if seen is None or seen[1] < ON_TOP[0] or abs(seen[0]) > ON_TOP[1]:
            return False
    return True


def _look(macro):
    window = macro.robloxWindow
    image = mssScreenshotNP(window.mx, window.my, window.mw, window.mh)
    cube = find_cube(cv2.cvtColor(image, cv2.COLOR_BGRA2BGR))
    return None if cube is None else ((cube[0] - image.shape[1] / 2) / cube[2] * CUBE_STUDS, cube[1] / image.shape[0])


def _walk(macro, key, studs):
    macro.keyboard.walk(key, studs / 28, False)


def _next_step(seen):
    """(key, studs) towards the spot to jump from, or None when there."""
    if seen is None:
        return "s", 4  # under the player or behind the camera, after a jump went past it
    side, height = seen
    if abs(side) > CENTERED:
        return "d" if side > 0 else "a", min(abs(side), MAX_STEP)
    off = height - JUMP_HEIGHT
    if abs(off) > HEIGHT_SLACK:
        return "w" if off > 0 else "s", min(max(abs(off) * STUDS_PER_HEIGHT, 0.7), MAX_STEP)
    return None


def _jump(macro):
    macro.keyboard.keyDown("w", False)
    macro.keyboard.keyDown("space", False)
    try:
        time.sleep(0.1)
        macro.keyboard.keyUp("space", False)
        time.sleep(JUMP_WALK - 0.1)
    finally:
        macro.keyboard.keyUp("space", False)
        macro.keyboard.keyUp("w", False)
    time.sleep(1.2)


def climb(macro):
    """True once the player stands on the Gummy Bee."""
    time.sleep(0.8)
    for _ in range(TRIES):
        for _ in range(LOOKS):
            if is_stopped():
                return False
            seen = _look(macro)
            print(f"Gummy Bee: {'not seen' if seen is None else f'{seen[0]:+.1f} studs sideways, height {seen[1]:.3f}'}")
            if seen is not None and seen[1] >= ON_TOP[0]:
                if on_top(macro):
                    return True
                continue  # still falling
            step = _next_step(seen)
            if step is None:
                print("Gummy Bee: jumping")
                _jump(macro)
                break
            _walk(macro, *step)
            time.sleep(0.4)
    return on_top(macro)
