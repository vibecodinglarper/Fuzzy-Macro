"""Climb onto the Gummy Bee, the purple cube floating over its claim pad.

Gumdrops only open Gummy Bear's lair from on top of it. The flight from the cannon lands on the pad, but up to 9 studs
to the side and often too close, where a jump only hits the cube from below. So: one look, one step sideways, one step
back, one jump. A miss isn't patched up on the pad: the trip starts over.
"""
import cv2
import numpy as np

from modules.controls.sleep import is_stopped, pause_aware_time as time
from modules.screen.screenshot import mssScreenshotNP

PURPLE = (135, 60, 90), (158, 200, 235)
TEAL = (78, 130, 130), (92, 255, 255)
CUBE_STUDS = 6.6  # from how far the cube moved on screen for walks of a known length
CENTERED = 1.2  # studs
ON_TOP = 0.53, 3.3  # the cube is at least this far down the screen, and within this many studs sideways
# How far down the screen the cube is. Closer is lower, as the camera looks down on it. A jump from 0.36-0.37 landed
# on top in 4 of 5 tries, from 0.40 and up in none. Under 0.33 the player is on the ledge below the pad.
JUMP_FROM, ON_PAD = 0.365, 0.33
STUDS_PER_HEIGHT = 260  # three steps back of a known length moved it 254 to 336 studs per screen height
MAX_STEP = 9.0  # studs
JUMP_WALK = 0.42  # seconds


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


def _step(macro, studs, towards, away):
    """Walk once, if it's far enough to matter."""
    if abs(studs) > CENTERED:
        macro.keyboard.walk(towards if studs > 0 else away, min(abs(studs), MAX_STEP) / 28, False)


def climb(macro):
    """True once the player stands on the Gummy Bee."""
    time.sleep(0.8)
    if on_top(macro):  # the flight sometimes ends there
        return True
    seen = _look(macro)
    if seen is None or seen[1] < ON_PAD or is_stopped():
        print(f"Gummy Bee: not on its pad, {seen}")
        return False
    side, close = seen[0], (seen[1] - JUMP_FROM) * STUDS_PER_HEIGHT
    print(f"Gummy Bee: {side:+.1f} studs sideways, {close:+.1f} too close")
    _step(macro, side, "d", "a")
    if seen[1] >= ON_TOP[0]:  # up there already, on a wing: the step sideways is all it takes
        time.sleep(0.4)
        return on_top(macro)
    _step(macro, close, "s", "w")
    time.sleep(0.4)
    print(f"Gummy Bee: jumping from {_look(macro)}")
    keyboard = macro.keyboard
    keyboard.keyDown("w", False)
    keyboard.keyDown("space", False)
    try:
        time.sleep(0.1)
        keyboard.keyUp("space", False)
        time.sleep(JUMP_WALK - 0.1)
    finally:
        keyboard.keyUp("space", False)
        keyboard.keyUp("w", False)
    time.sleep(1)
    climbed = on_top(macro)
    print("Gummy Bee: on top" if climbed else "Gummy Bee: missed")
    return climbed
