"""Quests leave a field alone for a while after the player died there right after arriving."""
import types
from unittest import mock

from modules.macro import gather
from modules.quest_planning import choose_quest_gather


def test_a_quest_for_a_deadly_field_waits():
    me = types.SimpleNamespace(fieldSettings={"cactus": {"shape": "e_lol"}, "spider": {"shape": "e_lol"}}, logger=mock.Mock(),
                               deadlyFields={})
    for name in ("noteDeadlyField", "questFieldSettings"):
        setattr(me, name, types.MethodType(getattr(gather.GatherMixin, name), me))
    row = {"id": ("black bear", 0), "giver": "black bear", "title": "x", "row": 0, "action": "gather_cactus", "kind": "gather",
           "field": "cactus", "color": None, "status": "incomplete"}
    settings = {"black_bear_quest": True, "fields": [], "fields_enabled": []}
    assert choose_quest_gather([row], settings, me.questFieldSettings())["field"] == "cactus"
    me.noteDeadlyField("cactus")
    assert choose_quest_gather([row], settings, me.questFieldSettings()) is None
