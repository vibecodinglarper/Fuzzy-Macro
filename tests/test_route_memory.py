import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from modules.macro.route_memory import RouteMemory, find_prompt


class World:
    def __init__(self, target):
        self.x = self.y = 0
        self.target = target
        self.steps = 0

    def walk(self, key, tiles):
        self.steps += 1
        self.x += tiles * {"d": 1, "a": -1}.get(key, 0)
        self.y += tiles * {"w": 1, "s": -1}.get(key, 0)

    def at(self):
        return abs(self.x - self.target[0]) <= 1 and abs(self.y - self.target[1]) <= 1


def trip(memory, target):
    world = World(target)
    return find_prompt(memory, "r", world.walk, world.at, lambda: False), world.steps


def test_learns_where_a_route_ends_up(tmp_path):
    memory = RouteMemory(str(tmp_path / "routes.json"))
    found, first = trip(memory, (-3, -3))
    assert found and first > 2
    found, second = trip(memory, (-3, -3))
    assert found and second <= 2


def test_a_good_route_takes_no_extra_steps(tmp_path):
    memory = RouteMemory(str(tmp_path / "routes.json"))
    memory.record("r", True, (3, 0))
    assert trip(memory, (0, 0)) == (True, 0)


def test_miss_and_stop(tmp_path):
    memory = RouteMemory(str(tmp_path / "routes.json"))
    assert trip(memory, (40, 40))[0] is False
    assert memory.load()["r"][-1]["reached"] is False
    assert find_prompt(memory, "s", lambda *a: None, lambda: False, lambda: True) is False
    assert "s" not in memory.load()


def test_broken_file(tmp_path):
    path = tmp_path / "routes.json"
    path.write_text("{oops")
    memory = RouteMemory(str(path))
    assert memory.correction("r") is None
    memory.record("r", True)
    assert memory.load()["r"][0]["reached"]
