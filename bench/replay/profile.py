"""Movement profiles and value tables (YAML)."""

from __future__ import annotations

import copy
from pathlib import Path

from modules.misc import token_picker

PROFILES_DIR = Path(__file__).resolve().parents[1] / "profiles"


def _load_yaml(path):
    try:
        import yaml
    except ImportError as exc:
        raise SystemExit("The bench reads YAML profiles: pip install pyyaml") from exc
    with open(path, encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise SystemExit(f"{path}: expected a mapping at the top level")
    return data


def resolve(path_or_name):
    """A path, or a bare name looked up in bench/profiles/ (with or without .yaml)."""
    path = Path(path_or_name)
    if path.exists():
        return path
    for candidate in (PROFILES_DIR / path_or_name, PROFILES_DIR / f"{path_or_name}.yaml"):
        if candidate.exists():
            return candidate
    raise SystemExit(f"no profile or value table named {path_or_name}")


def load_profile(path_or_name):
    if path_or_name == token_picker.BLUE["name"]:
        return copy.deepcopy(token_picker.BLUE)
    path = resolve(path_or_name)
    data = _load_yaml(path)
    data.setdefault("name", path.stem)
    return data


def load_values(path_or_name):
    data = _load_yaml(resolve(path_or_name))
    data.setdefault("default", 1.0)
    data.setdefault("classes", {})
    return data
