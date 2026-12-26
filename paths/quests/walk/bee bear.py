# Bee Bear stands in front of the hives, by the Dandelion fence. Measured from hive 3.
self.keyboard.tileWalk("w", 3)
self.keyboard.tileWalk("a", 14 + 9.2 * (3 - self.setdat["hive_number"]))
self.keyboard.tileWalk("s", 12)
for _ in range(4):
    self.keyboard.press(".")
self.keyboard.tileWalk("d", 2)
for _ in range(8):
    if is_stopped():
        break
    sleep(0.3)
    if self.isBesideE(["talk", "bee bear"]):
        break
    self.keyboard.tileWalk("w", 1)
