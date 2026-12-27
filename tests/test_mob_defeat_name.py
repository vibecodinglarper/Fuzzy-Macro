import pytest

from modules.macro.mobs import MobMixin


@pytest.mark.parametrize("target, text, counts", [
    ("werewolf", "defeated rhino beetle! (+1 battle point)", False),
    ("werewolf", "defeated werewolf! (+5 battle points)", True),
    ("werewolf", "defeated rhino beetle! defeated werewolf!", True),
    ("rhinobeetle", "defeated rhino beetle!", True),
    ("werewolf", "", True),
    (None, "defeated rhino beetle!", True),
])
def test_a_defeat_counts_unless_it_names_another_mob(target, text, counts):
    macro = MobMixin.__new__(MobMixin)
    macro.mobRunTarget = target
    macro.readBlueText = lambda: text
    assert macro.defeatIsForTarget() is counts
