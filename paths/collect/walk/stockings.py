# Starts at the hive. Out past Sunflower, along the hub's edge toward Clover and left to the fireplace.
# Distances follow NatroTeam's walking route.
self.walkToRamp()
self.keyboard.multiTileWalk(["s", "a"], 47.25)
self.keyboard.tileWalk("a", 40.5)
self.keyboard.tileWalk("s", 8.5)
self.keyboard.tileWalk("a", 43)
self.keyboard.tileWalk("w", 13)
# Face the same way as the cannon's route, so the same small steps and the same claim walk fit.
for _ in range(2):
    self.keyboard.press(",")
