import time

from modules.misc import sprinkler_recovery as recovery


def _sight(tx, ty, distance=8.0):
    return (tx, ty, distance, "Sprinkler", 0.85, None)


def _run(runtime, sightings):
    """(time, player x, sprinkler offset x) -> the first time one is trusted."""
    for now, player_x, tx in sightings:
        runtime["current_x"] = player_x
        if recovery.trusted(runtime, [_sight(tx, 0.0)], now):
            return now
    return None


def test_a_sprinkler_that_keeps_its_place_is_trusted():
    # the player moves about, the sprinkler stays at 9 tiles
    assert _run({}, [(100.0, 1.4, 7.6), (100.6, 2.0, 7.2), (101.2, 1.0, 8.1), (101.8, 1.6, 7.4)]) == 101.8


def test_a_burst_is_not_enough():
    assert _run({}, [(100.0 + i * 0.1, 1.4, 7.6) for i in range(10)]) is None


def test_sightings_in_different_places_are_not_trusted():
    assert _run({}, [(100.0 + i, 0.0, 7.0 + 3.0 * i) for i in range(6)]) is None


def test_old_sightings_do_not_count():
    assert _run({}, [(100.0 + i * 4, 0.0, 8.0) for i in range(6)]) is None


def test_seeing_one_inside_starts_over():
    runtime = {}
    assert _run(runtime, [(100.0, 0.0, 8.0), (101.0, 0.0, 8.0), (102.0, 0.0, 8.0)]) is None
    recovery.note_inside(runtime)
    assert _run(runtime, [(102.5, 0.0, 8.0)]) is None


def test_two_sprinklers_in_one_scan_count_once():
    runtime = {"current_x": 0.0, "current_y": 0.0}
    both = [_sight(8.0, 0.0), _sight(8.5, 0.0, 8.5)]
    assert recovery.trusted(runtime, both, 100.0) is None
    assert recovery.trusted(runtime, both, 102.0) is None
    assert recovery.trusted(runtime, both, 103.0) is None
    assert recovery.trusted(runtime, both, 104.0) == both[0]


def test_a_failed_search_is_not_repeated_at_once():
    runtime = {}
    assert recovery.may_search(runtime)
    recovery.search_failed(runtime)
    assert not recovery.may_search(runtime)
    runtime["sprinkler_search_failed"] = time.time() - recovery.RETRY_AFTER_FAILED
    assert recovery.may_search(runtime)
