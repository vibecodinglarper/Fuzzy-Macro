"""Where the player stands on the field, measured from the sprinkler, at any recent moment.

The sprinkler is the zero point. Between two sightings of it the position is carried on by the walks. `current_x/current_y`
only change when a walk ends, but the scanners keep looking while the player walks: a token seen halfway would be placed as
if the player still stood where the walk began, tiles away from where it lies, and a sprinkler would "correct" the position
to a wrong one. So everything seen in a picture is placed from where the player was when that picture was taken.

In recordings of 24 gathers this took the median error of a token seen on the move from 0.72 to 0.25 tiles, and the worst
tenth from 3.7 to 0.7. Measuring the movement from the flowers themselves was tried too, and was worse than the walks.
"""
from __future__ import annotations

import math
import threading
import time

KEY = "field_position"
LAG = 0.08  # seconds from a key press until the movement is in a captured picture
HISTORY = 10.0  # seconds
USUAL_SPEED = 7.0  # tiles per second, until a walk has been timed
MIN_TIMED = 0.5  # tiles; shorter walks say little about the speed


class Walks:
    """The distance walked so far, as a list of (time, x, y) corners."""

    def __init__(self):
        self.lock = threading.RLock()
        self.corners = []
        self.walked = (0.0, 0.0)
        self.counted = (0.0, 0.0)  # what of it is already in current_x/current_y
        self.going = None  # (start, dx, dy, tiles) of the stretch being walked now
        self.speed = USUAL_SPEED

    def start(self, dx, dy, now):
        with self.lock:
            self.corners.append((now, *self.walked))
            self.going = (now, dx, dy, math.hypot(dx, dy))

    def stop(self, now):
        with self.lock:
            if self.going is None:
                return
            began, dx, dy, tiles = self.going
            if tiles >= MIN_TIMED and now > began:
                self.speed += 0.3 * (tiles / (now - began) - self.speed)
            self.going = None
            self.walked = (self.walked[0] + dx, self.walked[1] + dy)
            self.corners.append((now, *self.walked))
            while len(self.corners) > 2 and self.corners[1][0] < now - HISTORY:
                self.corners.pop(0)

    def at(self, when):
        with self.lock:
            if self.going and when > self.going[0]:
                began, dx, dy, tiles = self.going
                part = min((when - began) * self.speed / tiles, 1.0) if tiles else 1.0
                return self.walked[0] + dx * part, self.walked[1] + dy * part
            after = self.walked
            for index in range(len(self.corners) - 1, -1, -1):
                then, x, y = self.corners[index]
                if then <= when:
                    if index + 1 == len(self.corners):
                        return x, y
                    until, next_x, next_y = self.corners[index + 1]
                    part = (when - then) / (until - then) if until > then else 1.0
                    return x + (next_x - x) * part, y + (next_y - y) * part
                after = (x, y)
            return after


def walks(runtime):
    return runtime.setdefault(KEY, Walks())


def count(runtime, tx, ty):
    """A walk is over: add it to the position."""
    track = walks(runtime)
    with track.lock:
        runtime["current_x"] = runtime.get("current_x", 0.0) + tx
        runtime["current_y"] = runtime.get("current_y", 0.0) + ty
        track.counted = track.walked


def at(runtime, frame_time):
    """The position when the picture of `frame_time` was taken. Without walks on record, the position as it is."""
    x, y = runtime.get("current_x", 0.0), runtime.get("current_y", 0.0)
    track = runtime.get(KEY)
    if track is None or not frame_time:
        return x, y
    with track.lock:
        then = track.at(frame_time - LAG)
        return (runtime.get("current_x", 0.0) + then[0] - track.counted[0], runtime.get("current_y", 0.0) + then[1] - track.counted[1])


def since(runtime, frame_time):
    """How far the player has walked since that picture, for turning an offset seen in it into one from here."""
    x, y = at(runtime, frame_time)
    now_x, now_y = at(runtime, time.time() + LAG)
    return now_x - x, now_y - y


def sprinkler_seen(runtime, spot, offset, frame_time):
    """Put the position right: the sprinkler at `spot` was seen at `offset`. Planned targets move along with it, because
    where they lie was worked out from the same wrong position. Returns the (x, y) correction."""
    track = runtime.get(KEY)
    if track is None:
        before = runtime.get("current_x", 0.0), runtime.get("current_y", 0.0)
        runtime["current_x"], runtime["current_y"] = spot[0] - offset[0], spot[1] - offset[1]
        return runtime["current_x"] - before[0], runtime["current_y"] - before[1]
    with track.lock:
        x, y = at(runtime, frame_time)
        dx, dy = spot[0] - offset[0] - x, spot[1] - offset[1] - y
        runtime["current_x"] = runtime.get("current_x", 0.0) + dx
        runtime["current_y"] = runtime.get("current_y", 0.0) + dy
    scan_lock = runtime.get("scan_lock") or threading.Lock()
    with scan_lock:
        for key in ("latest_target", "locked_target"):
            if isinstance(runtime.get(key), dict):
                runtime[key] = moved(runtime[key], dx, dy)
        if isinstance(runtime.get("latest_targets"), list):
            runtime["latest_targets"] = [moved(target, dx, dy) for target in runtime["latest_targets"]]
    return dx, dy


def moved(target, dx, dy):
    if not isinstance(target, dict) or target.get("future_x") is None or target.get("future_y") is None:
        return target
    return {**target, "future_x": target["future_x"] + dx, "future_y": target["future_y"] + dy}
