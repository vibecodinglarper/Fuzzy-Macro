"""Offline bench for Fuzzy Macro's AI Gather. Puts src/ on the path so the macro's modules import."""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
