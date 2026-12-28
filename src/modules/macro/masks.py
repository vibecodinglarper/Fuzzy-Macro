"""Puts the right mask on before a gather.

The shop screen is the only place known to say for certain which mask is worn, so the first gather that wants a mask
goes and looks. After that the macro knows, and only travels again when a field wants a different one.
"""
import os

import modules.controls.mouse as mouse
import modules.screen.ocr as ocr
from modules.controls.sleep import is_stopped, pause_aware_time as time
from modules.macro import gummy_bee
from modules.misc import mask_choice
from modules.screen.screenshot import mssScreenshot

ATTEMPTS = 2
HASTE_WAIT = 30  # seconds to let haste from the last gather run out; routes are replayed by time
CONFIRM_READS = 6
PROMPT_READS = 4  # the prompt slides in, and bright walls behind it can turn "shop" into "snop"
HIVE_STARTS = ("demon",)  # their shops are left of the hives, so these routes don't start at the cannon
HIVE_SPACING = 9.2  # tiles between hive slots


def splitLeadIn(steps):
    """(camera keys pressed before the cannon's E, the steps from that E on). A person takes a second or two over
    those turns while standing still, so they can be pressed at once. Nothing is split off if anything else comes first."""
    turns = []
    for index, (action, value) in enumerate(steps):
        if action == "down" and value == "e":
            return turns, steps[index:]
        if action not in ("wait", "down", "up") or (action != "wait" and value not in (",", ".")):
            break
        if action == "down":
            turns.append(value)
    return [], steps


class MaskMixin:
    def ensureMask(self, field, minutes=None):
        """Returns True if the mask this field wants is known to be on. The gather goes ahead either way."""
        mask = mask_choice.wanted_mask(self.setdat, field, minutes)
        if mask is None:
            return False
        if getattr(self, "wornMask", None) == mask:
            return True
        skipped = self.__dict__.setdefault("skippedMasks", set())
        if mask in skipped:
            return False
        if mask not in HIVE_STARTS and self.setdat.get("walk_to_fields", False):
            return False  # the way there needs the red cannon
        name = f"{mask.title()} Mask"
        if not os.path.isfile(f"../paths/masks/{mask}.py"):
            skipped.add(mask)
            self.logger.webhook("", f"No route to the {name} yet, so it won't be put on. Record one with the route recorder", "orange")
            return False

        state = mask_choice.UNKNOWN
        for attempt in range(ATTEMPTS):
            self.logger.webhook("", f"Travelling: {name}, Attempt {attempt + 1}", "light blue")
            if not self.travelToMaskRoute(mask) or is_stopped():
                return False
            self._waitForHasteToEnd()
            self.location = "collect"
            self.missingRouteItem = None
            self.runPath(f"masks/{mask}")
            if is_stopped():
                return False
            if self.missingRouteItem:
                break
            self._openMaskShop()
            state = self._equipFromShop(mask)
            self._leaveMaskShop()
            if state != mask_choice.UNKNOWN or is_stopped():
                break
            self.logger.webhook("", f"Couldn't see the {name} in its shop", "orange", "screen")
            self.reset(convert=False)

        if state == mask_choice.EQUIPPED:
            self.wornMask = mask
            self.logger.webhook("", f"{name} is on", "bright green", "screen")
        else:
            skipped.add(mask)
            why = "it isn't owned" if state == mask_choice.NOT_OWNED else "its shop couldn't be reached or read"
            if self.missingRouteItem:
                why = f"no {self.missingRouteItem} found in the inventory, and the way there needs them"
            self.logger.webhook("", f"Leaving the {name} for the rest of this session: {why}", "orange")
        if self.location != "spawn" and not is_stopped():
            self.reset(convert=False)
        return state == mask_choice.EQUIPPED

    def travelToMaskRoute(self, mask):
        """Go to where this mask's route was recorded from: left of the hives, or the red cannon."""
        name = f"{mask.title()} Mask"
        if mask not in HIVE_STARTS:
            return self.travelViaCannon(name)
        for _ in range(ATTEMPTS):
            if self.location != "spawn":
                self.logger.webhook("", f"Returning to hive before {name.lower()}", "light blue")
                if not self.reset(convert=False):
                    return False
            self.lineUpAtHoneyDispenser()
            self.location = "collect"
            if is_stopped():
                return False
            for _ in range(3):  # the prompt takes a moment to show, and bees in front of it can spoil a reading
                time.sleep(0.4)
                if self.isBesideE(["dispenser"]):
                    return True
            self.logger.webhook("", "Missed the Honey Dispenser", "orange", "screen")
        self.__dict__.setdefault("skippedMasks", set()).add(mask)
        self.logger.webhook("", f"Leaving the {name} for the rest of this session: the way there starts at the Honey Dispenser, which couldn't be reached", "orange")
        return False

    def lineUpAtHoneyDispenser(self):
        """End at the same spot in front of the Honey Dispenser from every hive slot.

        Being pushed into a corner undoes whatever the walk there was off by. There are two: the last hive against the
        green block left of it, and the dispenser against the shop wall.
        """
        slot = int(self.setdat["hive_number"])
        if not self.cannonFromHive:
            slot = 3  # reset couldn't find the hive and left us in front of slot 3
        # Across to the last hive in the open: sliding along the hives, the player can get stuck in the gap between two.
        if slot < 6:
            self.keyboard.tileWalk("a", HIVE_SPACING * (6 - slot))
        self.keyboard.tileWalk("w", 5)  # until the last hive stops it
        self.keyboard.tileWalk("a", 4)
        self.keyboard.multiTileWalk(["w", "a"], 2)  # into the corner
        self.keyboard.tileWalk("s", 4)  # well clear of the block; diagonally the player stays stuck on it
        # Wide enough to reach the wall before the dispenser, whose slanted front stops the player anywhere along it.
        self.keyboard.multiTileWalk(["s", "a"], 4.5)
        self.keyboard.tileWalk("a", 10)
        self.keyboard.tileWalk("w", 7.5)  # along the wall into the corner
        # Out to where the prompt shows. Nothing corrects this step, so not while haste still changes the speed.
        self._waitForHasteToEnd()
        self.keyboard.multiTileWalk(["s", "d"], 3)

    def _maskShopPrompt(self):
        """Which of the shop's two prompts shows, "openshop" or "leaveshop", or None."""
        for read in range(PROMPT_READS):
            if read:
                time.sleep(0.4)
            if is_stopped():
                break
            text = self._compactPromptText(self.getTextBesideE())
            for prompt in ("openshop", "leaveshop"):
                if self._findNearWord(text, prompt):
                    return prompt
        return None

    def _openMaskShop(self):
        """Press E at the shop, unless the recorded route already did."""
        time.sleep(1)
        if not is_stopped() and self._maskShopPrompt() == "openshop":
            self.keyboard.press("e")

    def _leaveMaskShop(self):
        if not is_stopped() and self._maskShopPrompt() == "leaveshop":
            self.keyboard.press("e")
            time.sleep(1)

    def _readMaskShop(self, mask):
        window = self.robloxWindow
        image = mssScreenshot(window.mx, window.my, window.mw, window.mh)
        state, box = mask_choice.read_shop(ocr.ocrRead(image), mask)
        if box is None:
            return state, None
        x, y = mask_choice.box_center(box)
        # A Retina capture has more pixels than the window has points.
        scale = image.width / window.mw
        return state, (window.mx + x / scale, window.my + y / scale)

    def _equipFromShop(self, mask):
        time.sleep(1)
        state, button = self._readMaskShop(mask)
        if state != mask_choice.EQUIP:
            return state
        # Read twice: a button that moved or changed in between is not clicked.
        time.sleep(0.3)
        state, again = self._readMaskShop(mask)
        if state != mask_choice.EQUIP or max(abs(button[0] - again[0]), abs(button[1] - again[1])) > 5:
            return state if state != mask_choice.EQUIP else mask_choice.UNKNOWN
        mouse.moveTo(*again)
        mouse.click()
        self.wornMask = None
        for _ in range(CONFIRM_READS):
            time.sleep(0.5)
            if is_stopped():
                break
            if self._readMaskShop(mask)[0] == mask_choice.EQUIPPED:
                return mask_choice.EQUIPPED
        return mask_choice.UNKNOWN

    def _waitForHasteToEnd(self):
        if not self.setdat.get("haste_compensation", False):
            return
        deadline = time.time() + HASTE_WAIT
        while time.time() < deadline and not is_stopped():
            if self.keyboard.currentSpeed() <= self.setdat["movespeed"] + 0.5:
                return
            time.sleep(0.5)

    def climbGummyBee(self):
        return gummy_bee.climb(self)

    def playRoute(self, steps, movespeed=None):
        """Replay a recorded route: ("down"|"up", key), ("wait", seconds) and ("use", inventory item)."""
        if movespeed and abs(movespeed - self.setdat["movespeed"]) > 0.1:
            self.logger.webhook("", f"This route was recorded at {movespeed} movespeed and yours is {self.setdat['movespeed']}; it may miss", "orange")
        turns, steps = splitLeadIn(steps)
        for key in turns:
            self.keyboard.press(key)
        held = []
        # Every step is timed from the first wait: waits that each ran a little late used to add up to a second.
        # Not from the first key, which can take a second or two to look up the Roblox window.
        due = None
        try:
            for action, value in steps:
                if is_stopped():
                    return
                if action == "wait":
                    due = self.keyboard.holdUntil((time.perf_counter() if due is None else due) + value)
                elif action == "use":
                    # From the inventory, so it doesn't matter what is in the hotbar.
                    self.canDetectNight = False  # gumdrops lead into Gummy Bear's lair, which is dark; a reset turns it on again
                    if not self.useItemInInventory(value):
                        self.missingRouteItem = value
                        return
                    due = None  # taking the item isn't part of the recorded timing
                elif action == "down":
                    held.append(value)
                    self.keyboard.keyDown(value, False)
                elif value in held:
                    held.remove(value)
                    self.keyboard.keyUp(value, False)
        finally:
            for key in held:
                self.keyboard.keyUp(key, False)
