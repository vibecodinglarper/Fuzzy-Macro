# Starts at the hive. Out past Sunflower, up the ladders by the 5 bee gate into Clover and left to the fireplace.
# Distances follow NatroTeam's walking route; the ladders are felt for, because a tile beside one the character stands still.
self.walkToRamp()
self.keyboard.multiTileWalk(["s", "a"], 47.25)
self.keyboard.tileWalk("a", 30)
self.keyboard.tileWalk("w", 1) # half the tries came out a little too far from the hives
self.keyboard.tileWalk("a", 6)
self.climbLadder("a", "w", "s")
self.keyboard.tileWalk("a", 5)
self.keyboard.tileWalk("s", 8.5)
self.climbLadder("a", "s", "w")
self.keyboard.tileWalk("a", 37.5)
self.keyboard.tileWalk("w", 13)
