from modules.macro import hive


class Macro(hive.HiveMixin):
    def __init__(self):
        self.rejoins = 0

    def rejoin(self, rejoinMsg):
        self.rejoins += 1


def test_rejoins_after_several_resets_in_a_row_without_a_hive():
    macro = Macro()
    assert [macro.hiveIsLost(False) for _ in range(4)] == [False, False, True, False]
    assert macro.rejoins == 1


def test_a_reset_that_ends_at_the_hive_starts_the_count_again():
    macro = Macro()
    assert not any(macro.hiveIsLost(atHive) for atHive in (False, False, True, False, False))
    assert macro.rejoins == 0


def test_a_server_joined_without_claiming_a_hive_never_rejoins():
    macro = Macro()
    macro.resetsWithoutHive = None
    assert not any(macro.hiveIsLost(False) for _ in range(10))
    assert macro.rejoins == 0
