import modules.controls.mouse as mouse
from modules.controls.keyboard import shiftPresses
from modules.controls.sleep import is_stopped, pause_aware_time as time
from modules.screen import virtual_display
from modules.screen.shiftLock import detect_shift_lock, detect_shift_lock_with_retries


class ShiftLockMixin:
    def _detect_shift_lock_state_with_retries(self):
        def detect():
            self.robloxWindow.setRobloxWindowBounds(setYOffset=False)
            return detect_shift_lock(self.robloxWindow)

        return detect_shift_lock_with_retries(detect, sleep=time.sleep)

    def ensure_shift_lock_off(self, reason=""):
        try:
            detection = self._detect_shift_lock_state_with_retries()
        except Exception:
            detection = None

        if not detection or detection.get("state") is None:
            return

        if detection["state"]:
            message = f"Shift Lock detected{f' during {reason}' if reason else ''}, turning it off"
            self.logger.webhook("", message, "dark brown")
            before = shiftPresses()
            self.keyboard.press("shift")
            if shiftPresses() != before:
                self._shiftLockSent = False
            time.sleep(0.35)

    def enableShiftLock(self):
        # Shift only toggles, so a lock that is already on would be turned off by it.
        if mouse.pinned():
            return
        # Enabling Shift Lock snaps the cursor to the window centre. Since Roblox 0.741 that
        # jump is applied as mouse movement and swings the camera, so centre the cursor first.
        mouse.moveTo(self.robloxWindow.mx + self.robloxWindow.mw // 2, self.robloxWindow.my + self.robloxWindow.mh // 2)
        before = shiftPresses()
        self.keyboard.press("shift")
        self._shiftLockSent = shiftPresses() != before # also true of one a pause delayed

    def releaseShiftLock(self):
        """Press Shift to turn Shift Lock off, also from a cleanup after Stop."""
        # After Stop, only undo a press that reached the game: the key toggles, so it could turn it on.
        if virtual_display.active() and is_stopped() and not getattr(self, "_shiftLockSent", False):
            return
        before = shiftPresses()
        self.keyboard.press("shift", cleanup=True)
        if shiftPresses() != before:
            self._shiftLockSent = False

    def releaseLeftoverShiftLock(self):
        """Turn off a Shift Lock nobody asked for, such as one left on by a stop in the middle of a gather: with the
        cursor held in the centre no button can be clicked. Returns whether there was one."""
        if self.isGathering or not mouse.pinned():
            return False
        self.logger.webhook("", "Shift Lock was left on, turning it off", "dark brown")
        self.disableShiftLock()
        self._gatherShiftLockEnabled = False
        return True

    def disableShiftLock(self):
        if mouse.pinned() is False:
            return
        # Wait for Roblox to release Shift Lock before cursor movement can turn the camera.
        self.releaseShiftLock()
        time.sleep(0.3)
