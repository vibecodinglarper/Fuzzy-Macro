# Walking routes: what each try taught

One line per lesson. Read this before changing a route, add to it after.

- All: the camera faces the hives after a reset, and `ramp_to_field/bamboo` ends facing the same way as the cannon path does.
- Black Bear: 7 tiles back from the ramp stopped short of his pad three times in a row, 10 reached it.
- Panda Bear: the cannon route's last turns don't fit, because walking ends further south in Bamboo. South of the blender the platform is too high to jump. 13 tiles north it can be climbed.
- Panda Bear: two hops, or one long one, fly over the platform into Blue Flower. The battle leaderboard blocks a straight walk south.
- Panda Bear, untested shortcut: the green 5 bee arch by the hub opens straight onto the red floor by the Snowbear.
- Honey Wreath: the cannon's base stops the character, so go round the back. The prompt says "uninspired" until Black Bear's Honey Wreath quest is done.
- Brown Bear: his ledge can't be climbed from the front, its ramp is on the left. Walking right along the ledge passes in front of his disk, so use the side wall as the fixed point and come back 3 tiles left.
- Talking: once is enough for a quest, and a second talk hands out the bear's other one. More talks only replay tips.
- Science Bear: he is up the ramp by the 10 bee gate, next to the Beesmas Lights and the yellow cannon (12). The corner behind the honey machine is a fixed point to start the climb from.
- Pro Shop: just inside the 10 bee gate, past the honey dispenser and the memory match. "Open Shop" shows anywhere in the room.
- Science Bear to Pro Shop: hopping off his ledge to the left lands in Bamboo, not at the shop.
- Bee Bear: in front of the hives by the All-Time board, not on the far side of Dandelion.
- Royal jellies: roll the silver (rare) bees. Bee Bear's second quest asks for one, so take that quest first.
- Panda Bear: a fixed sidestep past the leaderboard fails, 3 tiles caught its frame and 4.5 fell off the ledge. `self.walkMoves(key, tiles)` tells whether a step really moved the character (blocked reads about 0.3, moving about 28). Use it for any tight gap.
- Resetting empties the bag. Never reset with pollen in it; walk home and convert, or walk from the hive to the Honey Wreath.
- Honey Wreath: walk right into the wall, then step back 4 tiles.
- Honey Wreath tokens: it drops 8 in a ring around the pad, each worth 1/8 of the pollen, so all of them pay 1 honey per pollen. The usual pickup walk got 4. The hive pays about 1.1 at 17 bees, so stretching a gather to fill the bag for the wreath isn't worth it.
- Blue Flower and Bamboo: the usual walk home ended wedged in a wooden corner beside the hives at 24 movespeed, also with its sleeps scaled by speed. The walk from the ramp in reverse (`field_to_hive/walk`) found the hive both times and takes 23 to 27 seconds instead of 58 to 75. Push 20 tiles into the wall behind the hives before stepping back 4.5: 10 stopped short of it.
- Cactus: the ramp route in reverse found the hive (46 seconds). Rose: the same trick drifted off course in the field's own part and missed; the usual `field_to_hive/rose` ended in front of the hives (68 seconds), so Rose has no file in `walk`.
- `field_to_hive/dandelion.py` held keys for fixed seconds, which fell short at 24 movespeed. Its sleeps are now scaled by `28/ws`; not tested in game yet.
- A walk home that misses the hive now sweeps right after sweeping left, before it resets. Look in `src/data/user/missed_hive` for a picture of each field's latest miss.
- Missed hives, Blue Flower after 8 minutes of gathering: the walk ended in Sunflower, short of the hives. From there, straight ahead is the gift and the block beside pad 3, so the second try steps left twice on the way forward. It ends on the ramp behind the red cannon, and needs 9.5 tiles back to pass the last hive on the way left. Tried in game from the red wall by Sunflower: hive found.
- Missed hives, Bamboo: the walk ended beside the gift, and the second try stayed stuck on the front of the red cannon's block, because two steps of 5 left don't clear its ramp. Both sweeps then pass too far in front of the hives and end at the club, so a third try goes up to the wall there and sweeps back right. Tried in game from the corner by the cannon: hive found. One step of 20 left instead also works there, but from the honey dispenser it ends in Dandelion's fence. Test with pollen in the bag: an empty one never shows "Make Honey".
- Sprinkler shop: finished badges have to be collected by hand (badge menu, press the badge, press Collect) before the guild counts them; 13 were waiting. The guild is the yellow building beside Pine Tree Forest, and the wall right of its door is the fixed point. Walked in steps with pictures once, not yet in one go.
- Dandelion: the walk from the ramp in reverse found the hive both times. The game can also move the player to a server where they own no hive: three resets in a row without a hive now make the macro rejoin.
- Beesmas Stockings: up two ladders by the 5 bee gate. A tile beside a ladder the character just stands there, so `self.climbLadder(key, first, other)` feels for it. A ladder sticks out of its wall, so step off the wall before going sideways. With 50 bees around, a standing view still reads up to 16 in `walkMoves`, a climb 40 to 60. Walked 5 of 5 times at 29 movespeed.
- Honey Storm: on the white strip beside Clover, 15 to 19.5 tiles straight back from the Stockings. Ends facing the hives, like the cannon's route.
- Beesmas Feast: about 60 seconds through Pumpkin, 2 of 2 times at 29 movespeed. Not tried at another speed.
