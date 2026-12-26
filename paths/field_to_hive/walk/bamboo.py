# The walk from the ramp in reverse. Starts at the center of the field facing the hives, ends in front of the hive row on the ramp side.
self.keyboard.tileWalk("d", 10)
self.keyboard.multiTileWalk(["w", "d"], 31.5)
self.keyboard.tileWalk("w", 23.5)
self.keyboard.multiTileWalk(["w", "d"], 67.5)
# The wall behind the hives is the fixed point.
self.keyboard.tileWalk("w", 20)
self.keyboard.tileWalk("s", 4.5)
