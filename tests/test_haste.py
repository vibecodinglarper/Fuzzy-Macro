"""The macro's walks are as long as its reading of the haste stacks is right. Buff bars saved from Windows Roblox."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from modules.submacros import hasteCompensation

BARS = Path(__file__).parent / "buffs"


@pytest.fixture
def speed(monkeypatch):
    monkeypatch.setattr(hasteCompensation.sys, "platform", "win32")
    monkeypatch.chdir(Path(__file__).parents[1] / "src")
    clock = [100.0]
    monkeypatch.setattr(hasteCompensation, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    reader = hasteCompensation.HasteCompensationRevamped(SimpleNamespace(isRetina=False, multi=1, mx=0, my=0, yOffset=21, mw=760), 20)

    def read(name, later=1.0):
        clock[0] += later
        monkeypatch.setattr(reader, "screenshotBuff", lambda: Image.open(BARS / f"{name}.png").convert("RGBA"))
        return round(reader.getHaste(), 1)

    return read


@pytest.mark.parametrize("name, expected", [("haste-1", 22), ("haste-5", 36), ("haste-7", 34), ("haste-8", 43.2), ("haste-10", 40),
                                            ("haste-10-dim", 48), ("melody", 20)])  # 5, 8 and the dim 10 with a bear morph: 24
def test_the_stacks_are_read(speed, name, expected):
    assert speed(name) == expected


def test_one_unreadable_frame_keeps_the_count(speed):
    assert speed("haste-10") == 40
    assert speed("melody", later=0.1) == 40
    assert speed("melody", later=0.5) == 20
