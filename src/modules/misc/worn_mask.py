"""Reads which mask is worn from its icon right of the hotbar, so the macro doesn't have to visit a shop to find out.

The equipment icons there include the mask's. The shops say the same: on 2026-12-16 the icon changed from Diamond to
Gummy the moment its page said "Equipped". Only masks with a picture in images/masks can be recognised. For any other,
or a covered icon, the answer is None and the macro goes to the shop as before. Over 1560 pictures from the game it read
none wrong.

To add one, stand anywhere with the mask on, take a screenshot of the Roblox window, and run from src/:
  python -m modules.misc.worn_mask demon <screenshot.png>
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

ICONS = Path(__file__).resolve().parents[2] / "images" / "masks"
SIZE = 20  # pixels, from a 1920x1080 window. Other window sizes haven't been checked; a misfit reads as None
AREA = (240, 480, 150)  # searched: from and to this far right of the middle, and this far up from the bottom
CLOSE = 24.0  # colour difference per pixel. The right icon gives 0 to 24: the live screen is sharper than a saved JPEG, and
              # bright ground shines through. The wrong mask never came under 28
CLEAR = 8.0  # how much better than the next mask it has to fit


def _icons():
    return {path.stem: cv2.imread(str(path)) for path in sorted(ICONS.glob("*.png"))}


def _area(image):
    middle, (start, end, up) = image.shape[1] // 2, AREA
    return image[max(0, image.shape[0] - up):, middle + start:middle + end]


def _distance(area, icon):
    """(difference per pixel, where) of the best fit."""
    lowest, _, place, _ = cv2.minMaxLoc(cv2.matchTemplate(area, icon, cv2.TM_SQDIFF))
    return (max(lowest, 0.0) / icon.size) ** 0.5, place


def read(image):
    """The worn mask in a BGR picture of the whole Roblox window, or None."""
    area = _area(image)
    if min(area.shape[:2]) < SIZE:
        return None
    fits = sorted((_distance(area, icon)[0], mask) for mask, icon in _icons().items() if icon is not None)
    if not fits or fits[0][0] > CLOSE or (len(fits) > 1 and fits[1][0] - fits[0][0] < CLEAR):
        return None
    return fits[0][1]


def look(macro):
    """The worn mask on screen right now, or None."""
    from modules.screen.screenshot import mssScreenshotNP

    window = macro.robloxWindow
    image = mssScreenshotNP(window.mx, window.my, window.mw, window.mh)
    if image.shape[1] != window.mw:  # a Retina capture has more pixels than the window has points
        image = cv2.resize(image, (int(window.mw), int(window.mh)), interpolation=cv2.INTER_AREA)
    return read(np.ascontiguousarray(image[:, :, :3]))


def update(macro):
    """Set macro.wornMask to what the screen shows. What is known stays when the icon can't be read."""
    if not macro.setdat.get("mask_auto_equip", False):
        return
    try:
        seen = look(macro)
    except Exception as error:
        print(f"Could not read the worn mask: {error}")
        return
    if seen and seen != getattr(macro, "wornMask", None):
        macro.wornMask = seen
        macro.logger.webhook("", f"{seen.title()} Mask is on", "light blue")


def learn(mask, picture):
    """Save this mask's icon from a picture taken with it on. Uses the known icons to find its place."""
    image = cv2.imread(str(picture))
    if image is None:
        raise SystemExit(f"Can't read {picture}")
    if read(image):
        raise SystemExit(f"This picture already shows the {read(image)} mask. Put the {mask} mask on first.")
    area = _area(image)
    # Every mask's icon has the same shape and orange ring, so a known one fits best in the same place.
    _, (x, y) = min(_distance(area, icon) for icon in _icons().values() if icon is not None)
    target = ICONS / f"{mask}.png"
    cv2.imwrite(str(target), area[y:y + SIZE, x:x + SIZE])
    return target


if __name__ == "__main__":
    print("Saved", learn(*sys.argv[1:3]), "- look at it: it should show the mask inside an orange ring.")
