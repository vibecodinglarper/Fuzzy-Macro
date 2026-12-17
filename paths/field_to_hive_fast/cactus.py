# cactus to the hive by way of Pine Tree's cannon. Starts at the center of the field facing the hive (after faceDirection south).
for _ in range(3):
    self.keyboard.slowPress(".")
self.keyboard.walk("w", 15)
for _ in range(3):
    self.keyboard.slowPress(",")
self.runPath("field_to_hive_fast/pine tree")
