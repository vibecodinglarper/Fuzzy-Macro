"""Two optional changes to how Fuzzy AI Gather chooses its next token. The replay bench runs the same code.

Blue token picker: scores tokens by what they are worth to a blue hive, instead of by the field's preferred token list.
Ignored tokens stay ignored.

Whole field: the usual limit is a circle as wide as the field's short side, 2.7 tiles in Blue Flower, whose long side
reaches 12. With this on the limit has the field's own shape. The same fifth of each side is kept back from the edges, so
the player never goes nearer to the close ones than before.
"""
from __future__ import annotations

import math

TILES_PER_MS = 18.0 / 4000.0  # field dimensions are walk times at 18 studs/s, and a tile is 4 studs
EDGE_RESERVE = 0.2

# Weights are guesses. Compare changes on recordings first: python -m bench.replay <recordings> --profile <file>
BLUE = {
    "name": "blue",
    "weights": {
        "default": 1.0,
        "classes": {
            "Blue Boost": 8, "Token Link": 7, "Focus": 6, "Inspire Token": 6, "Haste": 5, "Melody": 5, "Baby Love": 5,
            "Pollen Haze": 4, "Pulse": 4, "Blue Bomb Sync": 4, "Bomb": 2, "Treat": 1, "Blueberry": 1,
            "Red Boost": 0.3, "Rage Token": 0.3, "Flame Fuel": 0.2, "Inferno Token": 0.2,
        },
    },
    "scoring": {
        "distance_offset": 0.3, "distance_exp": 1.25, "confidence_exp": 0.5,
        "cluster_radius": 1.6, "cluster_bonus": 0.25, "outside_leash": 0.35,
    },
}


def score(profile, name, distance, confidence, home, leash):
    """What walking `distance` tiles to this token is worth; `home` is how far from the start it ends."""
    weights, scoring = profile["weights"], profile.get("scoring", {})
    value = float((weights.get("classes") or {}).get(name, weights.get("default", 1.0)))
    value /= (float(scoring.get("distance_offset", 0.3)) + distance) ** float(scoring.get("distance_exp", 1.25))
    value *= max(confidence, 1e-3) ** float(scoring.get("confidence_exp", 0.0))
    if home > leash:
        value *= float(scoring.get("outside_leash", 0.35))
    return value


def field_limits(dimensions, center):
    """(left, right, bottom, top) in tiles from where the gather started, or None when the field's place isn't known."""
    try:
        half_up, half_right = (float(value) * TILES_PER_MS * (1 - EDGE_RESERVE) for value in dimensions)
        x, y = (float(value) for value in center)
    except (TypeError, ValueError):
        return None
    if not all(map(math.isfinite, (half_up, half_right, x, y))) or min(half_up, half_right) <= 0:
        return None
    return x - half_right, x + half_right, y - half_up, y + half_up


def inside(limits, x, y):
    left, right, bottom, top = limits
    return left <= x <= right and bottom <= y <= top
