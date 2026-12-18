import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from modules.macro import events  # noqa: E402


class Macro(events.EventDetectionMixin):
    def __init__(self, beesmas):
        self.beesmas = beesmas


def test_beesmas_tasks_are_skipped_out_of_season():
    macro = Macro(beesmas=False)
    for item in ("stockings", "feast", "samovar", "lid_art", "candles", "winter_memory_match"):
        assert macro.beesmasSkips(item)
    assert not macro.beesmasSkips("blueberry_dispenser")
    assert not macro.beesmasSkips("mega_memory_match")


def test_beesmas_tasks_run_in_season():
    assert not Macro(beesmas=True).beesmasSkips("feast")


def test_every_beesmas_task_is_a_collect_task():
    from modules.macro import game_data
    assert events.BEESMAS_COLLECTS <= set(game_data.collectData)
