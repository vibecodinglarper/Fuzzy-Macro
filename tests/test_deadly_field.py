"""Quests leave a field alone for a while after the player died there right after arriving."""
import types
from unittest import mock

from modules.macro import gather
from modules.quest_planning import choose_quest_gather


def player():
    me = types.SimpleNamespace(fieldSettings={"cactus": {"shape": "e_lol"}, "spider": {"shape": "e_lol"}}, logger=mock.Mock())
    for name in ("noteFieldDeath", "safeQuestFields"):
        setattr(me, name, types.MethodType(getattr(gather.GatherMixin, name), me))
    return me


def test_a_quick_death_skips_only_that_field_for_a_while():
    me = player()
    with mock.patch.object(gather.time, "time", return_value=1000):
        me.noteFieldDeath("cactus", 14)
        assert list(me.safeQuestFields()) == ["spider"]
    with mock.patch.object(gather.time, "time", return_value=1000 + gather.DEADLY_FIELD_SECONDS):
        assert list(me.safeQuestFields()) == ["cactus", "spider"]


def test_a_death_later_in_the_gather_changes_nothing():
    me = player()
    me.noteFieldDeath("cactus", 146)
    assert list(me.safeQuestFields()) == ["cactus", "spider"]


def test_a_quest_for_that_field_waits():
    me = player()
    row = {"id": ("black bear", 0), "giver": "black bear", "row": 0, "action": "gather_cactus", "kind": "gather", "field": "cactus",
           "color": None, "status": "incomplete"}
    settings = {"black_bear_quest": True, "fields": [], "fields_enabled": []}
    assert choose_quest_gather([row], settings, me.safeQuestFields())["field"] == "cactus"
    me.noteFieldDeath("cactus", 14)
    assert choose_quest_gather([row], settings, me.safeQuestFields()) is None

