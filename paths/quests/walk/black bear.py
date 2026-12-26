# Starts at the hive. Black Bear's pad is on the ground in front of the cannon platform, at the foot of the ramp.
self.walkToRamp()
self.keyboard.tileWalk("s", 10)
# Small steps right with a prompt check after each: walking on past the pad ends behind him, out of range.
for _ in range(16):
    if is_stopped():
        break
    sleep(0.3)
    if self.isBesideE(["talk", "black"]):
        break
    self.keyboard.tileWalk("d", 1)
