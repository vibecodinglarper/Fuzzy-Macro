# Walk to Clover from the hive, then turn left to face Brown Bear's ledge beside the red machine.
self.walkToRamp()
self.runPath("ramp_to_field/clover")
for _ in range(2):
    self.keyboard.press(",")
# Out of the field until the ledge stops the character, left to the foot of its ramp, and up.
self.keyboard.tileWalk("d", 4)
self.keyboard.tileWalk("w", 28)
self.keyboard.tileWalk("a", 9)
self.keyboard.tileWalk("w", 3)
# Along the ledge into the side wall, a fixed point, then back onto his disk until his prompt shows.
self.keyboard.tileWalk("d", 24)
self.keyboard.tileWalk("w", 2.5)
for _ in range(10):
    if is_stopped():
        break
    sleep(0.3)
    if self.isBesideE(["talk", "brown"]):
        break
    self.keyboard.tileWalk("a", 1)
