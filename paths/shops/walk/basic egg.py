# The Basic Egg machine at the end of the Sunflower fence.
self.keyboard.tileWalk("w", 5)
self.keyboard.tileWalk("d", 12 - 9.2 * (3 - self.setdat["hive_number"]))
self.keyboard.tileWalk("s", 14)
for _ in range(4):
    self.keyboard.press(".")
self.keyboard.tileWalk("d", 7)
self.keyboard.tileWalk("w", 16)
