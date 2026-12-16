"""Shorter pauses between AI Gather moves.

The gather loop presses the mouse before each pattern pass and releases it after, and each of those calls sleeps
pyautogui's 0.1 s. AI Gather walks once per pass, so the player stood still for 0.2 s after every walk: about half
of the gather in the first Windows recording. A scan of a frame taken after the walk is ready in about 0.08 s.

With fast moves on, the mouse calls don't sleep. The pass ends once such a scan is in, so the next target never comes
from a frame taken before or during the walk. It never waits longer than the 0.2 s it replaces.
"""
from __future__ import annotations

import time

PATTERN = "fuzzy_ai_gather"  # blooms_ai has its own settle times
MAX_WAIT = 0.2
IDLE_PASS = 0.1  # a pass without a walk: about one scan, so an idle gather doesn't spin
POLL = 0.005
FRAME_LAG = 0.04  # a frame is stamped once grabbed, so one stamped this soon after a walk may still show it

_walked = None  # the runtime that walked in this pass
_pass_started = 0.0


def fast(settings, pattern):
    return pattern == PATTERN and bool(settings.get("ai_gather_fast_moves", False))


def start_pass():
    global _walked, _pass_started
    _walked = None
    _pass_started = time.perf_counter()


def note_walk(runtime, ended):
    """The player stopped at `ended` (time.time())."""
    global _walked
    runtime["fresh_scan_started"] = None
    runtime["last_walk_end"] = ended
    _walked = runtime


def note_scan_frame(runtime, frame_time):
    """A token scan starts on a frame captured at `frame_time` (time.time())."""
    ended = runtime.get("last_walk_end")
    if ended is not None and runtime.get("fresh_scan_started") is None and frame_time is not None and frame_time >= ended + FRAME_LAG:
        runtime["fresh_scan_started"] = time.time()


def scan_is_fresh(runtime):
    """True once a scan of a frame taken after the last walk has stored its target."""
    started = runtime.get("fresh_scan_started")
    return started is not None and float(runtime.get("latest_scan_time") or 0.0) > started


def end_pass():
    """Wait until the next pass has something new to go on."""
    if _walked is None:
        time.sleep(max(0.0, IDLE_PASS - (time.perf_counter() - _pass_started)))
        return
    deadline = time.perf_counter() + MAX_WAIT
    while not scan_is_fresh(_walked) and _walked.get("ready", True):
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return
        time.sleep(min(POLL, remaining))
