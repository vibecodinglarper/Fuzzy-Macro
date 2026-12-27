# The walk from the ramp in reverse. Starts at the center of the field facing the hives, ends in front of the hive row on the ramp side.
self.keyboard.multiTileWalk(["w", "a"], 33)
self.keyboard.tileWalk("w", 38)
self.keyboard.tileWalk("d", 3.75)
self.keyboard.tileWalk("a", 60)
self.keyboard.tileWalk("w", 1.5)
self.keyboard.tileWalk("d", 5)
self.keyboard.tileWalk("s", 10)
self.keyboard.tileWalk("a", 7.8)
self.keyboard.tileWalk("w", 31)
self.keyboard.multiTileWalk(["w", "d"], 67.5)
# The wall behind the hives is the fixed point.
self.keyboard.tileWalk("w", 20)
self.keyboard.tileWalk("s", 4.5)
