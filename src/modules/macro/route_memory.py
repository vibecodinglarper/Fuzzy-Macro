"""Remembers how walking routes ended, so a route that ends off target gets corrected on the next trips."""
import json
import os
import time
from statistics import median

KEEP = 30  # trips kept per route
STEP = 1.5  # tiles between two looks for the prompt
RINGS = 2


def square_search(rings=RINGS):
    """(key, tiles) moves that walk a widening square around the starting point."""
    moves = []
    length = 1
    keys = ["w", "d", "s", "a"]
    index = 0
    while length <= rings * 2:
        for _ in range(2):
            moves += [(keys[index % 4], STEP)] * length
            index += 1
        length += 1
    return moves + [(keys[index % 4], STEP)] * (length - 1)


def offset_of(moves):
    right = sum(tiles * {"d": 1, "a": -1}.get(key, 0) for key, tiles in moves)
    forward = sum(tiles * {"w": 1, "s": -1}.get(key, 0) for key, tiles in moves)
    return right, forward


class RouteMemory:
    def __init__(self, path):
        self.path = path

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as file:
                data = json.load(file)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def record(self, route, reached, offset=None):
        """offset: where the prompt was found after a search, in tiles (right, forward). None: right where the route ended."""
        data = self.load()
        trips = data.setdefault(route, [])
        trips.append({"time": int(time.time()), "reached": bool(reached), "offset": list(offset) if offset else None})
        data[route] = trips[-KEEP:]
        try:
            temporary = f"{self.path}.tmp"
            with open(temporary, "w", encoding="utf-8") as file:
                json.dump(data, file)
            os.replace(temporary, self.path)
        except OSError as error:
            print(f"Could not save the route memory: {error}")

    def correction(self, route):
        """The (right, forward) tiles that fixed the latest misses of this route, or None while there are none."""
        found = [trip["offset"] for trip in self.load().get(route, []) if trip.get("offset")][-3:]
        if not found:
            return None
        return median(x for x, _ in found), median(y for _, y in found)


def find_prompt(memory, route, walk, atPrompt, stopped):
    """Call when a route has ended. Looks here, then at the learned spot, then around it. True once the prompt shows."""
    if atPrompt():
        memory.record(route, True)
        return True
    done = []

    def step(key, tiles):
        walk(key, tiles)
        done.append((key, tiles))
        return atPrompt()

    learned = memory.correction(route)
    plan = []
    if learned:
        right, forward = learned
        plan += [("d" if right > 0 else "a", abs(right))] if right else []
        plan += [("w" if forward > 0 else "s", abs(forward))] if forward else []
    for key, tiles in plan + square_search():
        if stopped():
            return False  # a stopped trip says nothing about the route
        if step(key, tiles):
            memory.record(route, True, offset_of(done))
            return True
    memory.record(route, False)
    return False
