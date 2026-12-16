# Recording a mask route

How to add one mask's shop route, as was done for the Diamond Mask on 2026-12-16. A person walks it once, the
agent checks, replays and commits it. Commands run from `src/` with the macro's Python
(`C:\Users\Otto\fuzzy-macro-env\Scripts\python.exe` on mango's PC, written `python` below).

## Rules

- **One Roblox, one agent.** Only one agent at a time may record or drive the game on a PC. `routeTools` refuses to
  start while another one is running, and so does the recorder, but neither can see a person. Two recorders at once
  once saved a Gummy walk as the Demon route, because both heard the same F7.
- **Ask first.** `start`, `cannon`, `replay` and `swap` take over the keyboard and mouse. Get a clear yes before each, say how
  long it takes, and tell the person that F3 or switching windows stops it. The recorder only listens, so it needs none.
- **The macro must be stopped**, with Roblox open in a server and the player's hive claimed.
- **Never buy anything.** Only `swap` clicks, and only a button reading exactly "Equip". If a mask isn't owned, stop.
- Leave `mask_auto_equip` and the rest of the person's settings as they are.

## Masks

| Mask | Shop | State |
| --- | --- | --- |
| diamond | Diamond Room, past the Cloud Obby | done, take 4 |
| demon | Lava Obby, behind the Honey Dispenser | done, take 1; starts at the dispenser instead of the cannon; replay 3 of 3, and a real swap; the default for red fields |
| gummy | Gummy Bear's Lair: gumdrops on top of the Gummy Bee; needs the Goo Hotshot Badge | take 3, which lands on the Gummy Bee, checked by `gummy_bee.py`; a real swap; retimed for the punctual playback: replay 3 of 3 |
| honey | Ace Shop, Badge Bearer's Guild | to record |
| bubble | Blue HQ | to record |
| fire | Red HQ | to record |

The locations other than diamond come from an online guide and haven't been checked in game. Ask which masks the
person owns, and go by what they say about the way there.

## Steps

1. **Start the recorder** in a terminal the person can see, and check that it printed "Ready":
   `python -m modules.submacros.routeRecorder demon`
   If the way there needs an item, ask which hotbar slot it is in and add it: `... routeRecorder gummy 6=gumdrops`.
   That key is then recorded as using the item, which the macro takes from the inventory. Nobody needs it in the hotbar.
2. **Put the player at the start** (about 30 seconds, needs a yes):
   `python -m modules.submacros.routeTools start demon --hive 1`
   That is the cannon, except for the masks in `HIVE_STARTS` (`src/modules/macro/masks.py`). Their shop is near the
   hives, so the macro walks to the Honey Dispenser and the route starts there. `--from-slot 4` tries that walk as if
   the hive were in slot 4.
   Give the hive the player has in this server; the saved setting can be out of date. "IN PLACE" and three rising
   beeps mean it worked. Don't let the person line up by hand: the first recordings failed because the camera faced
   the wrong way.
3. **The person records.** Tell them:
   - Don't walk or move the camera before starting. At the cannon the view is inside it; that is normal.
   - Wait until the haste icon is gone. Haste changes how far a jump goes, so the times can't be corrected afterwards.
   - F7 starts (one high beep). F7 again saves (two beeps). A long low beep means no keys were recorded.
   - Keys only, mouse movement and clicks are not recorded. Turn with `,` and `.` after F7, 45 degrees a press.
   - Land in the middle of platforms and pause a second before doorways, to leave room for error.
   - Stop at the shop when its "Open Shop" prompt shows. Don't press E there and don't click Equip.
   - After a bad take, press F7 to end it and ask to be put back at the start. Every take is kept.
4. **Check the take.** The recorder prints its length and number of key presses, and the last take becomes
   `paths/masks/<mask>.py`. A take of a second or two is an accident.
5. **Replay it** (about a minute, needs a yes):
   `python -m modules.submacros.routeTools replay demon --hive 1 --save-page`
   It should end with `SHOP: equipped` or `SHOP: equip`. Then look at `logs/routes/replay-demon/`, not only at the
   text. Replay it twice more before calling it reliable.
6. **Test the swap** (about two minutes, needs a yes), with a different mask on:
   `python -m modules.submacros.routeTools swap demon --hive 1`
   It should print `Shop read: equip` twice, then `equipped`, then `SWAP: the mask is on`. Compare the honey total in
   the first and last picture.
   Then save the mask's icon, so the macro can see it is on without a trip: take any picture of this run with the
   new mask on and the hotbar showing, and run `python -m modules.misc.worn_mask demon <picture>`. Look at the
   `src/images/masks/demon.png` it made, and commit it with the route. For Demon it took the boots instead: the mask was
   at (1258, 961) in a 1920x1080 picture, 20 pixels wide and high, so cut that out if the icon isn't the mask.
7. **Commit.** Check `tests/mask_pages/<mask>.json` for player names and delete those lines. Update the table above.
   Run `python -m pytest tests -q` from the repo root. Stage only this mask's files: the route, the page and this
   table. `git pull --rebase origin main`, then push to `main`.

## Going faster

- Record all the masks in one sitting, changing only the recorder's mask and going back to step 2 in between. The walks are
  the only part that needs the person's hands.
- Then do the replays in a row, and the swaps in a row. Each swap leaves a different mask on, so the next one is a
  real test without anyone changing masks by hand. Finish with the mask the person wants to wear.

## When it goes wrong

- **Wrong way from the start:** the take didn't begin where `routeTools start` left the player, or the camera was moved with the
  mouse. Record again.
- **Lands a little off:** record again rather than editing the times by hand.
- **Each replay misses somewhere else:** suspect the playback before the recording. On 2026-12-16 every wait ran a
  little late and a route ended up to a second behind, differently each time. `playRoute` now times every key from the
  start of the route, so try the unedited take first.
- **`Missed the Honey Dispenser`:** look at the `way-*.jpg` pictures in the same folder.
- **`MISSING from the inventory`:** the item wasn't found there, so the route ended early.
- **It beeps and waits:** Windows didn't let it bring Roblox to the front. The person has to click into Roblox.
- **`NOT IN PLACE`:** usually the wrong `--hive`.
- **`SHOP: unknown`:** look at `shop.jpg` and the printed text. `read_shop` in `src/modules/misc/mask_choice.py` only
  accepts a page naming this mask and no other. Fix that with a test; never loosen the rule about the Equip button.
- **`SHOP: not owned` for an owned mask:** some text on the page looks like a price to `read_shop`. Same advice.
- **A shop with several items that opens on another one:** not supported yet, the recorder doesn't record clicks. Try
  standing nearer the mask. If that doesn't help, stop and report it with a picture.
- **A different movespeed:** routes are timed, so they need about the speed they were recorded at (29 so far). The
  macro warns when it differs.
