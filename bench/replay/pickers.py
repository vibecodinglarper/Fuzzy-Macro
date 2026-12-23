"""Target pickers the bench can compare.

FuzzyPicker runs Fuzzy's own _find_best_token, lifted out of the pattern file with ast, so the
baseline is always the code being merged from upstream. ProfilePicker runs the same code with the blue token picker
on and a profile's weights: "blue" is the macro's own, the others are files in bench/profiles.

Both take a list of Token-like candidates with offsets from the player (tx, ty) and return the
chosen candidate or None.
"""

from __future__ import annotations

import ast
import heapq
import math
from pathlib import Path

from modules.misc import ai_gather_common as agc, token_picker

from bench.replay import geometry

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PATTERN = REPO_ROOT / "settings" / "defaults" / "patterns" / "fuzzy_ai_gather.py"
PICKER_FUNCTIONS = ("_get_importance", "_get_priority_rank", "_token_metrics", "_find_best_token")


class Candidate:
    """A token the picker may choose: its class name, confidence, offset from the player and age."""

    __slots__ = ("name", "class_id", "confidence", "tx", "ty", "age", "track", "box")

    def __init__(self, name, class_id, confidence, tx, ty, age=0.0, track=None, box=None):
        self.name = name
        self.class_id = class_id
        self.confidence = confidence
        self.tx = tx
        self.ty = ty
        self.age = age
        self.track = track
        self.box = box

    def __repr__(self):
        return f"Candidate({self.name!r}, tx={self.tx:.2f}, ty={self.ty:.2f})"


def _literal_constants(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name.isupper() or name.startswith("LABELS_"):
                try:
                    out[name] = ast.literal_eval(node.value)
                except Exception:
                    pass
    return out


def load_pattern_picker(pattern_path=DEFAULT_PATTERN):
    """Compile only the picker functions and literal constants from a pattern file."""
    source = Path(pattern_path).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(pattern_path))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in PICKER_FUNCTIONS]
    missing = set(PICKER_FUNCTIONS) - {node.name for node in functions}
    if missing:
        raise RuntimeError(f"{pattern_path} no longer defines {sorted(missing)}; update bench/replay/pickers.py")
    module = ast.Module(body=functions, type_ignores=[])
    code = compile(module, str(pattern_path), "exec")
    return code, _literal_constants(tree)


def _restore_types(settings):
    """meta.json stores sets as lists and int dict keys as strings; put them back."""
    out = dict(settings)
    for name in ("IGNORED_TOKENS",):
        if isinstance(out.get(name), list):
            out[name] = set(out[name])
    for name, value in list(out.items()):
        if name.startswith("LABELS_") and isinstance(value, dict):
            out[name] = {int(k): v for k, v in value.items()}
    return out


class FuzzyPicker:
    """The pattern's own picker. `changes` overrides its settings, e.g. WHOLE_FIELD=True."""

    def __init__(self, pattern_settings=None, pattern_path=DEFAULT_PATTERN, **changes):
        self.suffix = "+field" if changes.get("WHOLE_FIELD") else ""
        self.name = "fuzzy" + self.suffix
        code, constants = load_pattern_picker(pattern_path)
        namespace = {
            "agc": agc,
            "token_picker": token_picker,
            "heapq": heapq,
            "math": math,
            "width": 1,
            "size": 1.0,
            "FIELD_DRIFT_COMPENSATION": False,
            "FIELD_DIMENSIONS": None,
        }
        namespace.update(constants)
        namespace.update(_restore_types(pattern_settings or {}))
        # recordings from before the pattern kept this constant have the setting it comes from
        namespace["FIELD_CENTER"] = namespace.get("FIELD_CENTER") or namespace.get("pattern_field_center")
        namespace.update(changes)
        exec(code, namespace)
        self.namespace = namespace
        self._find_best = namespace["_find_best_token"]
        labels = namespace.get("LABELS_TOKENS") or {}
        self.labels = labels
        self.class_ids = {name: class_id for class_id, name in labels.items()}

    def pick_recorded(self, runtime, detections, pos):
        """Run the picker on one recorded scan, with the recorded geometry and position."""
        rt = dict(runtime)
        rt["current_x"], rt["current_y"] = pos
        dets = [(tuple(d["box"]), int(d["class_id"]), float(d["confidence"])) for d in detections]
        return self._find_best(rt, dets)

    def pick(self, candidates, player):
        """Pick among candidates at simulated positions."""
        rt = geometry.synthetic_runtime(player[0], player[1], self.labels)
        rt["token_labels"] = self.labels
        dets = []
        by_box = {}
        for cand in candidates:
            class_id = cand.class_id if cand.class_id is not None else self.class_ids.get(cand.name, -1)
            box = geometry.synthetic_box(player[0] + cand.tx, player[1] + cand.ty)
            dets.append((box, class_id, cand.confidence))
            by_box[box] = cand
        chosen = self._find_best(rt, dets)
        if not chosen:
            return None
        return by_box.get(tuple(chosen["box"]))


class ProfilePicker(FuzzyPicker):
    """The macro's blue token picker with any profile's weights: the pattern's own code, limits and ignored tokens."""

    def __init__(self, profile, pattern_settings=None, pattern_path=DEFAULT_PATTERN, **changes):
        settings = dict(pattern_settings or {})
        ignored = set(settings.get("IGNORED_TOKENS") or ()) | set(profile.get("ignore") or ())
        super().__init__(settings, pattern_path, TOKEN_PROFILE=profile, IGNORED_TOKENS=ignored, **changes)
        self.profile = profile
        self.name = profile.get("name", "profile") + self.suffix
