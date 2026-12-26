# Starts at the hive. The Honey Wreath stands on the cannon platform, on the far side of the red cannon.
self.walkToRamp()
# Two jumps up the ramp, then keep pushing right: the cannon's base stops the walk, so what follows always starts there.
for _ in range(2):
    self.keyboard.press("space", 0.1)
    self.keyboard.tileWalk("d", 7)
self.keyboard.tileWalk("d", 4)
# Around the back of the cannon, over the numbered pad and onto the wreath's pad
self.keyboard.tileWalk("w", 3)
self.keyboard.tileWalk("d", 11.5)
self.keyboard.tileWalk("s", 1.5)
# On to the wall behind the wreath, so the walk always stops at the same place, then back until the prompt shows (4 tiles in testing).
self.keyboard.tileWalk("d", 9)
for _ in range(9):
    if is_stopped():
        break
    sleep(0.3)
    if self.isBesideE(["admire", "wreath", "uninspired"]):
        break
    self.keyboard.tileWalk("a", 1)
