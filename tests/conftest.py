import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
for path in (ROOT, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
# The macro reads ./data files at import, so run from src/.
os.chdir(SRC)

import pytest


@pytest.fixture(autouse=True)
def _isolated_move_calibration(tmp_path, monkeypatch):
    """Walk calibration keeps its state in src/data/user; tests use a throwaway file."""
    from modules.misc import move_calibration

    monkeypatch.setattr(move_calibration, "state_file", lambda: tmp_path / "move_calibration.json")
    move_calibration.reset_state()
    yield
    move_calibration.reset_state()


@pytest.fixture(autouse=True)
def statisticsFile(tmp_path, monkeypatch):
    """Keep recorded statistics out of the real user data."""
    from modules.reports import statistics
    path = tmp_path / "statistics" / statistics.FILENAME
    monkeypatch.setattr(statistics, "_path", lambda: str(path))
    monkeypatch.setattr(statistics, "_pending", {})
    monkeypatch.setattr(statistics, "_counted", type(statistics._counted)(maxlen=64))
    monkeypatch.setattr(statistics, "_lastFlush", 0.0)
    return path
