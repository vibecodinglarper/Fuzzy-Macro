# Starts where the prompt shows, at the right edge of the round pad with the wreath behind it. The wreath drops
# 8 tokens in a ring around the pad: along the back, down the left side, across the front, then back over the middle.
time.sleep(2)
self.keyboard.walk("w", 0.25)
self.keyboard.walk("a", 0.6)
self.keyboard.walk("s", 0.5)
self.keyboard.walk("d", 0.6)
self.keyboard.walk("w", 0.25)
self.keyboard.walk("a", 0.6)
