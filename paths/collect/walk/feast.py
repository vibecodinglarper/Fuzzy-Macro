# Starts at the hive. Around through Pumpkin and down to the table beside Polar Bear.
# Distances follow NatroTeam's walking route.
self.walkToRamp()
self.keyboard.multiTileWalk(["s", "a"], 67.5)
for _ in range(4):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 31.5)
self.keyboard.tileWalk("a", 9)
self.keyboard.tileWalk("s", 9)
self.keyboard.tileWalk("a", 58.5)
self.keyboard.tileWalk("w", 49.5)
self.keyboard.tileWalk("a", 3.4)
self.keyboard.tileWalk("w", 36)
self.keyboard.tileWalk("d", 60)
self.keyboard.tileWalk("s", 60)
self.keyboard.tileWalk("a", 9)
self.keyboard.multiTileWalk(["w", "d"], 3.5)
self.keyboard.tileWalk("w", 8.5)
# The table stands on a step.
self.keyboard.press("space", 0.1)
self.keyboard.tileWalk("w", 5)
sleep(1)
