# Walk to Pineapple from the hive, turn around, and go along the front of the 10 bee gate to the shop's door.
self.walkToRamp()
self.runPath("ramp_to_field/pineapple")
for _ in range(4):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 24)
for _ in range(2):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 22)
for _ in range(2):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 8)
self.keyboard.tileWalk("d", 4)
self.keyboard.tileWalk("w", 12)
