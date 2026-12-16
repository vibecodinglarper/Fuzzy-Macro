import threading
import time

import pytest

from modules.misc import gather_pacing as pacing


def _walk(runtime, ended):
    pacing.start_pass()
    pacing.note_walk(runtime, ended)


def test_only_ai_gather_with_the_setting_on():
    assert pacing.fast({"ai_gather_fast_moves": True}, "fuzzy_ai_gather")
    assert not pacing.fast({"ai_gather_fast_moves": False}, "fuzzy_ai_gather")
    assert not pacing.fast({}, "fuzzy_ai_gather")
    assert not pacing.fast({"ai_gather_fast_moves": True}, "blooms_ai")


def test_a_scan_counts_only_with_a_frame_from_after_the_walk():
    now = time.time()
    runtime = {"latest_scan_time": now - 1}
    _walk(runtime, now - 1)
    pacing.note_scan_frame(runtime, now - 1.5)  # taken before the walk ended
    runtime["latest_scan_time"] = now + 5
    assert not pacing.scan_is_fresh(runtime)
    pacing.note_scan_frame(runtime, now - 1 + pacing.FRAME_LAG / 2)  # may still show the walk
    assert not pacing.scan_is_fresh(runtime)
    runtime["latest_scan_time"] = now - 1
    pacing.note_scan_frame(runtime, now)
    assert not pacing.scan_is_fresh(runtime)  # that scan is still running
    runtime["latest_scan_time"] = time.time() + 1
    assert pacing.scan_is_fresh(runtime)
    _walk(runtime, time.time())
    assert not pacing.scan_is_fresh(runtime)  # a new walk needs a new scan


def test_end_pass_stops_waiting_when_the_scan_lands():
    runtime = {"ready": True}
    _walk(runtime, time.time() - 1)
    pacing.note_scan_frame(runtime, time.time())
    timer = threading.Timer(0.05, lambda: runtime.update(latest_scan_time=time.time() + 1))
    timer.start()
    pacing.end_pass()
    assert runtime.get("latest_scan_time")  # returned because of the scan
    timer.join()


@pytest.mark.parametrize("runtime, shortest", [({"ready": True}, pacing.MAX_WAIT), ({"ready": False}, 0.0)])
def test_end_pass_gives_up_without_a_scan(monkeypatch, runtime, shortest):
    slept = []
    clock = [10.0]

    class Clock:
        perf_counter = staticmethod(lambda: clock[0])
        time = staticmethod(time.time)

        @staticmethod
        def sleep(seconds):
            slept.append(seconds)
            clock[0] += seconds

    monkeypatch.setattr(pacing, "time", Clock)
    _walk(runtime, time.time())
    pacing.end_pass()
    assert sum(slept) == pytest.approx(shortest)
    slept.clear()
    pacing.start_pass()  # nothing walked: wait about one scan, not zero
    pacing.end_pass()
    assert sum(slept) == pytest.approx(pacing.IDLE_PASS)
