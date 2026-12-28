# Starts at the hive. The walk to Clover, then on past the field to the storm's pad.
# Distances follow NatroTeam's walking route.
self.walkToRamp()
self.keyboard.multiTileWalk(["s", "a"], 44.75)
self.keyboard.tileWalk("a", 52.5)
self.keyboard.multiTileWalk(["s", "d"], 2.8)
self.keyboard.tileWalk("s", 6.7)
self.keyboard.tileWalk("a", 40.5)
self.keyboard.tileWalk("s", 5)
# Face the same way as the cannon's route, so the walk from here into Clover fits.
for _ in range(2):
    self.keyboard.press(",")
