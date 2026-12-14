import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import pytest


@pytest.fixture(autouse=True)
def _isolated_move_calibration(tmp_path, monkeypatch):
    """Walk calibration keeps its state in src/data/user; tests use a throwaway file."""
    from modules.misc import move_calibration

    monkeypatch.setattr(move_calibration, "state_file", lambda: tmp_path / "move_calibration.json")
    move_calibration.reset_state()
    yield
    move_calibration.reset_state()
