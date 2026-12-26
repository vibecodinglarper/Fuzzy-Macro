# Walk to Pineapple from the hive and turn around to face the 10 bee gate.
self.walkToRamp()
self.runPath("ramp_to_field/pineapple")
for _ in range(4):
    self.keyboard.press(".")
self.keyboard.tileWalk("w", 26)
# Along the ramp's long side into the corner behind the honey machine. Both walls stop the character there, so it is a fixed point.
for _ in range(2):
    self.keyboard.press(",")
self.keyboard.tileWalk("a", 6)
self.keyboard.tileWalk("w", 15)
self.keyboard.tileWalk("d", 32)
for _ in range(2):
    self.keyboard.press(".")
# Back to the foot of the ramp, onto it, up to the Beesmas Lights, then slide right to Science Bear.
self.keyboard.tileWalk("s", 25)
self.keyboard.tileWalk("a", 5)
self.keyboard.tileWalk("w", 38)
self.keyboard.multiTileWalk(["w", "d"], 20)
for _ in range(8):
    if is_stopped():
        break
    sleep(0.3)
    if self.isBesideE(["talk", "science"]):
        break
    self.keyboard.tileWalk("d", 1)
