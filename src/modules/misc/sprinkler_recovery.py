"""Gets AI Gather's tracked position back when it has drifted too far for its own sprinkler to look right.

Sprinklers detected outside the field are ignored, because they belong to someone else. "Outside" is worked out from the
tracked position, so once that has drifted far enough the player's own sprinkler counts as outside, and the sightings that
would correct the position are the ones thrown away. In a Blue Flower recording that lasted 238 seconds, with the player
against a wall and the sprinkler in plain view.

A sprinkler that keeps turning up in the same wrong place, with none seen inside the field, means the position is wrong.
"""
from __future__ import annotations

import math
import time

KEY = "outside_sprinklers"
WINDOW = 6.0  # seconds a sighting counts for
MIN_SIGHTINGS = 4
MIN_SPAN = 1.5  # seconds the agreeing sightings must cover
SAME_PLACE = 1.5  # tiles; walking blurs where a sprinkler seems to stand
RETRY_AFTER_FAILED = 2.0  # seconds between re-centring searches that find nothing


def note_inside(runtime):
    """A sprinkler was seen inside the field, so the tracked position is fine."""
    runtime[KEY] = []


def trusted(runtime, outside, now=None, at=None):
    """The nearest of the `outside` detections (tx, ty, distance, ...) that has kept its place, or None."""
    if not outside:
        return None
    now = time.time() if now is None else now
    at_x, at_y = at or (runtime.get("current_x", 0.0), runtime.get("current_y", 0.0))
    seen = [item for item in runtime.get(KEY) or [] if now - item[0] <= WINDOW]
    found = None
    for detection in sorted(outside, key=lambda item: item[2]):
        x, y = at_x + detection[0], at_y + detection[1]
        times = {item[0] for item in seen if math.hypot(item[1] - x, item[2] - y) <= SAME_PLACE} | {now}
        if found is None and len(times) >= MIN_SIGHTINGS and now - min(times) >= MIN_SPAN:
            found = detection
    if found is not None:
        runtime[KEY] = []
        return found
    runtime[KEY] = seen + [(now, at_x + item[0], at_y + item[1]) for item in outside]
    return None


def search_failed(runtime):
    runtime["sprinkler_search_failed"] = time.time()


def may_search(runtime):
    """False right after a search that found nothing: each one holds the player still for 0.6 s."""
    return time.time() - runtime.get("sprinkler_search_failed", 0.0) >= RETRY_AFTER_FAILED
