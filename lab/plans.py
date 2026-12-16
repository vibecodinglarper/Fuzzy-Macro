"""Lists of gathers to play one after the other in one sitting. No game here: lab/gather_game.py plays them."""
from __future__ import annotations

# How Fuzzy AI Gather is set up in every block, whatever the player's own field settings say.
GATHER = {"shape": "fuzzy_ai_gather", "start_location": "center", "distance": 1, "size": "m", "width": 5, "shift_lock": False,
          "field_drift_compensation": True, "invert_lr": False, "invert_fb": False, "turn": "none", "return": "walk", "backpack": 95,
          "sprinkler_offset_x": 0, "sprinkler_offset_y": 0}
SWITCHES = {"fast": "ai_gather_fast_moves", "field": "ai_gather_whole_field", "blue": "ai_gather_blue_picker"}
NORMAL = "normal"
AROUND = 3.5  # minutes a block takes besides the gather: the way there, the way back and converting
MASK_TRIP = 1.5  # minutes
DRIFT_MINUTES = 8  # in the run of 2026-12-15 the position was lost 163 s into the Blue Flower gather, for 245 s
MIN_MASK_MINUTES = 5  # the macro doesn't change masks for a shorter gather, so these are cut short once they run


def block(field, mins, switches=(), **more):
    return {"label": "+".join(switches) or NORMAL, "field": field, "mins": mins,
            "settings": {SWITCHES[name]: True for name in switches}, "stop_after": None, "mask": None, **more}


def check(mins=4):
    """Job 2: is the drift recovery any good, and are fast moves and the whole field worth turning on?"""
    return [block("blue flower", DRIFT_MINUTES), block("pine tree", mins), block("pine tree", mins, ("fast",)),
            block("blue flower", DRIFT_MINUTES, ("field",)), block("pine tree", mins, ("field",))]


def versus(field, switches, mins=4, pairs=3):
    """Off and on in turn, the second pair the other way round, so that lag, boosts and the server hit both alike."""
    off, on = block(field, mins), block(field, mins, tuple(switches))
    return [dict(item) for number in range(pairs) for item in ((off, on) if number % 2 == 0 else (on, off))]


def masks():
    """Job 3: the mask switch in real gathers. Ends with the Diamond Mask on."""
    def gather(field, mask):
        return block(field, MIN_MASK_MINUTES, stop_after=45, mask=mask, label=f"{mask} for {field}",
                     settings={"mask_auto_equip": True, "mask_blue_fields": "diamond", "mask_white_fields": "gummy"})
    return [gather("pine tree", "diamond"), gather("clover", "gummy"), gather("clover", "gummy"), gather("pine tree", "diamond")]


# The way to the Gummy Mask takes one gumdrop per try, and the macro tries twice before it gives up.
MASK_ITEMS = {"gumdrops": 2}


def minutes(blocks):
    total, worn = 0.0, None
    for item in blocks:
        total += (item["stop_after"] / 60 if item["stop_after"] else item["mins"]) + AROUND
        if item["mask"] and item["mask"] != worn:
            worn = item["mask"]
            total += MASK_TRIP
    return round(total)


def describe(blocks, items=None):
    lines = [f"{number}. {item['field']}, {item['label']}, " + (f"{item['stop_after']} s" if item["stop_after"] else f"{item['mins']:g} min")
             for number, item in enumerate(blocks, 1)]
    spend = ", ".join(f"up to {count} {name}" for name, count in (items or {}).items()) or "no items"
    return "\n".join([*lines, f"About {minutes(blocks)} minutes. Uses {spend}. Converts honey; buys nothing."])
