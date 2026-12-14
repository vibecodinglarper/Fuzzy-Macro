"""Target pickers the bench can compare.

FuzzyPicker runs Fuzzy's own _find_best_token, lifted out of the pattern file with ast, so the
baseline is always the code being merged from upstream. ProfilePicker scores with a movement
profile (bench/profiles/*.yaml).

Both take a list of Token-like candidates with offsets from the player (tx, ty) and return the
chosen candidate or None.
"""

from __future__ import annotations

import ast
import math
from pathlib import Path

from modules.misc import ai_gather_common as agc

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
    name = "fuzzy"

    def __init__(self, pattern_settings=None, pattern_path=DEFAULT_PATTERN):
        code, constants = load_pattern_picker(pattern_path)
        namespace = {
            "agc": agc,
            "math": math,
            "width": 1,
            "size": 1.0,
            "FIELD_DRIFT_COMPENSATION": False,
            "FIELD_DIMENSIONS": None,
        }
        namespace.update(constants)
        namespace.update(_restore_types(pattern_settings or {}))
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


class ProfilePicker:
    """Scores each candidate as value x proximity x confidence x cluster x age x zone x leash."""

    def __init__(self, profile):
        self.profile = profile
        self.name = profile.get("name", "profile")
        scoring = profile.get("scoring", {})
        self.weights = profile.get("weights", {})
        self.default_weight = float(self.weights.get("default", 1.0))
        self.class_weights = self.weights.get("classes", {}) or {}
        self.ignored = set(profile.get("ignore", []) or [])
        self.distance_offset = float(scoring.get("distance_offset", 0.3))
        self.distance_exp = float(scoring.get("distance_exp", 1.25))
        self.max_distance = float(scoring.get("max_distance", 8.0))
        self.confidence_exp = float(scoring.get("confidence_exp", 0.0))
        self.cluster_radius = float(scoring.get("cluster_radius", 1.6))
        self.cluster_bonus = float(scoring.get("cluster_bonus", 0.25))
        self.expiry_s = float(scoring.get("expiry_s", 0.0))
        self.expiry_penalty = float(scoring.get("expiry_penalty", 0.5))
        self.speed = float(scoring.get("speed_tiles_per_s", 0.0))
        leash = profile.get("leash", {}) or {}
        self.leash_radius = float(leash.get("radius", 6.0))
        self.leash_penalty = float(leash.get("penalty", 0.35))
        self.leash_hard = float(leash.get("hard", self.leash_radius + 2.5))
        sprinkler = profile.get("sprinkler", {}) or {}
        self.sprinkler_radius = float(sprinkler.get("radius", 0.0))
        self.sprinkler_bonus = float(sprinkler.get("bonus", 1.0))
        self.sprinkler_spots = [tuple(spot) for spot in sprinkler.get("spots", [[0.0, 0.0]])]
        self.zones = profile.get("zones", []) or []

    def weight(self, name):
        return float(self.class_weights.get(name, self.default_weight))

    def score(self, cand, player, candidates=()):
        if cand.name in self.ignored:
            return None
        distance = math.hypot(cand.tx, cand.ty)
        if distance > self.max_distance:
            return None
        fx, fy = player[0] + cand.tx, player[1] + cand.ty
        home = math.hypot(fx, fy)
        if home > self.leash_hard:
            return None
        score = self.weight(cand.name) / (self.distance_offset + distance) ** self.distance_exp
        if self.confidence_exp:
            score *= max(cand.confidence, 1e-3) ** self.confidence_exp
        if home > self.leash_radius:
            score *= self.leash_penalty
        if self.expiry_s and self.speed > 0:
            arrive_age = cand.age + distance / self.speed
            if arrive_age > self.expiry_s:
                score *= self.expiry_penalty
        if self.sprinkler_radius > 0 and any(math.hypot(fx - sx, fy - sy) <= self.sprinkler_radius for sx, sy in self.sprinkler_spots):
            score *= self.sprinkler_bonus
        for zone in self.zones:
            if math.hypot(fx - float(zone.get("x", 0.0)), fy - float(zone.get("y", 0.0))) <= float(zone.get("r", 0.0)):
                score *= float(zone.get("mult", 1.0))
        if self.cluster_bonus and candidates:
            nearby = sum(
                1
                for other in candidates
                if other is not cand and other.name not in self.ignored
                and math.hypot(other.tx - cand.tx, other.ty - cand.ty) < self.cluster_radius
            )
            score *= 1.0 + nearby * self.cluster_bonus
        return score

    def pick(self, candidates, player):
        best = None
        best_score = 0.0
        for cand in candidates:
            score = self.score(cand, player, candidates)
            if score is not None and score > best_score:
                best, best_score = cand, score
        return best

    def pick_recorded(self, runtime, detections, pos):
        labels = runtime.get("token_labels") or {}
        candidates = []
        for det in detections:
            box = tuple(det["box"])
            tx, ty = geometry.box_offset(runtime, box)
            name = det.get("name") or labels.get(int(det["class_id"]))
            candidates.append(Candidate(name, int(det["class_id"]), float(det["confidence"]), tx, ty, box=box))
        chosen = self.pick(candidates, pos)
        if chosen is None:
            return None
        return {"name": chosen.name, "box": chosen.box, "tx": chosen.tx, "ty": chosen.ty}
