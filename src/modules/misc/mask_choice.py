"""Which mask a field wants, and what a shop screen says about it. No input is sent from here."""
from __future__ import annotations

from difflib import SequenceMatcher

from modules.quest_planning import BLUE_FIELDS, RED_FIELDS

MASKS = ("diamond", "demon", "gummy", "honey", "bubble", "fire")
LEAVE = "leave"
MIN_GATHER_MINUTES = 5  # a trip to a mask shop isn't worth it for a shorter gather

EQUIPPED, EQUIP, NOT_OWNED, UNKNOWN = "equipped", "equip", "not owned", "unknown"


def field_color(field):
    field = str(field).replace("_", " ").strip().lower()
    return "blue" if field in BLUE_FIELDS else "red" if field in RED_FIELDS else "white"


def wanted_mask(settings, field, minutes=None):
    """The mask to wear in this field, or None to leave whatever is on."""
    if not settings.get("mask_auto_equip", False):
        return None
    try:
        if minutes is not None and float(minutes) < MIN_GATHER_MINUTES:
            return None
    except (TypeError, ValueError):
        pass
    mask = str(settings.get(f"mask_{field_color(field)}_fields", LEAVE)).strip().lower()
    return mask if mask in MASKS else None


def _letters(text):
    return "".join(ch for ch in str(text or "").lower() if ch.isalpha())


def _is_cost_heading(text):
    """"Crafting Cost" heads the ingredients, which stay on the page of a mask that is already owned."""
    return SequenceMatcher(None, text, "craftingcost").ratio() > 0.85


def read_shop(lines, mask):
    """(state, box of the Equip button or None) from OCR lines of [box, (text, confidence)].

    An unowned mask has a buy button in the same place, and these cost up to 5 billion honey. So EQUIP needs the
    wanted mask's name, no other mask's name, no word about buying apart from the "Crafting Cost" heading, and
    exactly one button that reads "Equip" and nothing else. Anything less is UNKNOWN, and nothing gets clicked.
    """
    read = [(line[0], _letters(line[1][0])) for line in lines or [] if len(line) > 1]
    read = [(box, text) for box, text in read if not _is_cost_heading(text)]
    joined = "".join(text for _, text in read)
    for other in MASKS:
        # "Bubble Bombs (Needs Bubble Mask)" is part of the Diamond Mask's own description
        joined = joined.replace(f"needs{other}mask", "")
    if f"{mask}mask" not in joined or any(f"{other}mask" in joined for other in MASKS if other != mask):
        return UNKNOWN, None
    if any(text in ("equipped", "unequip") for _, text in read):
        return EQUIPPED, None
    if any(word in joined for word in ("purchase", "buy", "cost", "craft", "cantafford", "notenough", "need")):
        return NOT_OWNED, None
    buttons = [box for box, text in read if text == "equip"]
    return (EQUIP, buttons[0]) if len(buttons) == 1 else (UNKNOWN, None)


def box_center(box):
    xs, ys = [point[0] for point in box], [point[1] for point in box]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
