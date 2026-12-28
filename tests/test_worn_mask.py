"""Reading the worn mask from the icons right of the hotbar. tests/hud has that corner of three real screens."""
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from modules.misc import worn_mask

HUD = Path(__file__).with_name("hud")


def screen(mask=None):
    image = np.full((1080, 1920, 3), 90, np.uint8)
    if mask:
        image[930:1080, 1200:1440] = cv2.imread(str(HUD / f"{mask}.png"))
    return image


@pytest.mark.parametrize("mask", ["demon", "diamond", "gummy"])
def test_the_worn_mask_is_read_from_a_real_screen(mask):
    assert worn_mask.read(screen(mask)) == mask


def test_the_live_screen_is_sharper_than_a_saved_picture():
    image = screen()
    image[930:1080, 1200:1440] = cv2.imread(str(HUD / "diamond-live.png"))
    assert worn_mask.read(image) == "diamond"


def test_anything_else_is_unknown():
    assert worn_mask.read(screen()) is None
    assert worn_mask.read(screen()[:10]) is None
    other = screen("diamond")
    icon = other[961:981, 1258:1278]
    icon[:] = icon[:, :, ::-1]  # the same shape in other colours, like a mask without a picture
    assert worn_mask.read(other) is None


def test_a_new_icon_is_found_by_its_shape(tmp_path, monkeypatch):
    """Learning Gummy while only Diamond is known gives the same 20 pixels."""
    monkeypatch.setattr(worn_mask, "ICONS", tmp_path)
    diamond = cv2.imread(str(Path(worn_mask.__file__).parents[2] / "images/masks/diamond.png"))
    cv2.imwrite(str(tmp_path / "diamond.png"), diamond)
    picture = tmp_path / "shot" / "screen.png"
    picture.parent.mkdir()
    cv2.imwrite(str(picture), screen("gummy"))
    worn_mask.learn("gummy", picture)
    assert worn_mask.read(screen("gummy")) == "gummy" and worn_mask.read(screen("diamond")) == "diamond"
    with pytest.raises(SystemExit, match="already shows"):
        worn_mask.learn("demon", picture)


@pytest.mark.parametrize("on, seen, known", [(True, "gummy", "gummy"), (True, None, "diamond"), (False, "gummy", "diamond")])
def test_the_macro_believes_the_screen(on, seen, known, monkeypatch):
    macro = SimpleNamespace(setdat={"mask_auto_equip": on}, wornMask="diamond", logger=SimpleNamespace(webhook=lambda *_: None))
    monkeypatch.setattr(worn_mask, "look", lambda _: seen)
    worn_mask.update(macro)
    assert macro.wornMask == known


def test_a_failed_screenshot_never_stops_a_gather(monkeypatch):
    def broken(_):
        raise OSError("no screen")

    monkeypatch.setattr(worn_mask, "look", broken)
    worn_mask.update(SimpleNamespace(setdat={"mask_auto_equip": True}))
