# The sprinkler shelf in the Badge Bearer's Guild (needs 15 badges): the yellow building beside Pine Tree Forest.
self.walkToRamp()
self.runPath("ramp_to_field/pine tree")
for _ in range(5):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 60)
self.keyboard.press(",")
self.keyboard.tileWalk("s", 6)
self.keyboard.tileWalk("a", 28)
self.keyboard.press(".")
self.keyboard.tileWalk("w", 6)
self.keyboard.tileWalk("d", 2)
# in through the door, up to the closed ACE door, and back to the shelf
self.keyboard.tileWalk("w", 28)
self.keyboard.tileWalk("s", 12)
for _ in range(4):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 4)
self.keyboard.tileWalk("d", 7)
self.keyboard.tileWalk("w", 4)
