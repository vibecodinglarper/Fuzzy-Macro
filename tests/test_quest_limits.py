"""What quests may use up or start on their own: goo, feeding, and quests the player keeps for themselves."""
import pytest

from modules.macro.quests import QuestMixin
from modules.quest_planning import is_gather_objective, make_quest_objectives, objective_allowed, only_beesmas_quest


@pytest.mark.parametrize("action, setting", [
    ("gathergoo_pepper", "quest_use_goo"), ("pollengoo_blue", "quest_use_goo"), ("feed_25_blueberry", "quest_feed_bees")])
def test_goo_and_feeding_can_be_left_to_the_player(action, setting):
    row, = make_quest_objectives("riley bee", "a quest", [action], ["incomplete"])
    assert objective_allowed(row, {})
    assert not objective_allowed(row, {setting: False})
    if setting == "quest_use_goo":
        assert is_gather_objective(row, {}) and not is_gather_objective(row, {setting: False})


@pytest.mark.parametrize("giver, only, read", [
    ("bucko bee", True, [True]), ("bucko bee", False, [False, True]), ("polar bear", True, [False, True])])
def test_only_beesmas_quests_leaves_the_normal_ones_unread(giver, only, read):
    macro, cards = QuestMixin(), []
    macro.setdat = {"quest_beesmas_only": only}
    macro.questCards, macro.questObservations, macro.questSetAside, macro._last_quest_title = {}, {}, {}, {}
    macro.beesmasOn = lambda: True

    def readQuestCard(_giver, _screens, _keepOpen, _log, _cache, card):
        cards.append(card)
        macro.questObservations[_giver] = []
        return ["gather_rose"]

    macro.readQuestCard = readQuestCard
    assert only_beesmas_quest(giver, macro.setdat) is (read == [True])
    assert macro.findQuest(giver) == ["gather_rose"]
    assert cards == read
