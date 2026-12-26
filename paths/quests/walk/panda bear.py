# Walk to Bamboo from the hive, north to where Panda Bear's platform is low enough to climb, then right until its face stops the character.
self.walkToRamp()
self.runPath("ramp_to_field/bamboo")
self.keyboard.tileWalk("w", 13)
self.keyboard.tileWalk("d", 14)
# One short hop up: a longer one carries the character over the platform into Blue Flower.
self.keyboard.keyDown("d")
self.keyboard.slowPress("space")
sleep(0.3)
self.keyboard.keyUp("d")
sleep(0.6)
# The battle leaderboard blocks the way south, and the gap between it and the ledge is only about a tile wide. Push south
# into it, then sidestep until pushing south moves the character: then the whole view shifts, while a blocked push leaves it still.
self.keyboard.tileWalk("s", 6)
for _ in range(12):
    if is_stopped() or self.walkMoves("s", 1.5):
        break
    self.keyboard.tileWalk("d", 0.5)
# South along the platform until his prompt shows.
for _ in range(20):
    if is_stopped():
        break
    sleep(0.3)
    if self.isBesideE(["talk", "panda"]):
        break
    self.keyboard.tileWalk("s", 1)
