"""Screen <-> field geometry for replays, using the same helpers the macro uses.

Field coordinates are tiles relative to the gather start, the frame the macro tracks as
current_x / current_y. A detection's offset from the player comes from the recorded homography.
"""

from __future__ import annotations

import numpy as np

from modules.misc import ai_gather_common as agc


def recorded_runtime(meta):
    """The parts of the macro runtime the picker and geometry need, rebuilt from meta.json."""
    rt = meta.get("runtime", {})
    homography = rt.get("homography")
    if homography is None:
        capture = meta.get("capture") or {}
        homography = agc.compute_homography(capture.get("width") or agc.ROBLOX_VIEWPORT_WIDTH, capture.get("height") or agc.ROBLOX_VIEWPORT_HEIGHT)
    labels = rt.get("token_labels") or meta.get("pattern", {}).get("LABELS_TOKENS") or {}
    return {
        "token_crop": tuple(rt.get("token_crop") or (agc.AT_CROP[0], agc.AT_CROP[1], agc.INPUT_WIDTH, agc.INPUT_HEIGHT)),
        "homography": np.array(homography, dtype=np.float64),
        "token_labels": {int(k): v for k, v in labels.items()},
    }


def box_offset(runtime, box):
    """(tx, ty) tiles from the player to a model-space box, exactly as the pattern computes it."""
    x1, y1, x2, y2 = box
    cx, cy = agc.model_point_to_capture(runtime, (x1 + x2) / 2.0, (y1 + y2) / 2.0)
    return agc.relative_distance(cx, cy, runtime["homography"])


def offset_to_box(runtime, tx, ty, half=12.0):
    """The inverse of box_offset: a model-space box whose centre sits (tx, ty) tiles from the player."""
    inverse = np.linalg.inv(np.asarray(runtime["homography"], dtype=np.float64))
    point = np.array([[[tx, -ty]]], dtype=np.float64)
    cap_x, cap_y = agc.cv2.perspectiveTransform(point, inverse)[0][0]
    cap_y -= 15.0  # relative_distance adds 15 px before transforming
    left, top, crop_w, crop_h = runtime["token_crop"]
    mx = (cap_x - left) * agc.INPUT_WIDTH / float(crop_w)
    my = (cap_y - top) * agc.INPUT_HEIGHT / float(crop_h)
    return (mx - half, my - half, mx + half, my + half)


# A runtime whose homography maps an encoded box straight to (field - player). The simulator uses it
# to hand Fuzzy's real picker tokens at simulated positions without a camera.
_SCALE = 10.0
_OFFSET = 5000.0


def synthetic_runtime(player_x, player_y, labels):
    homography = np.array(
        [
            [1.0 / _SCALE, 0.0, -_OFFSET / _SCALE - player_x],
            [0.0, -1.0 / _SCALE, (15.0 + _OFFSET) / _SCALE + player_y],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    return {
        "token_crop": (0, 0, agc.INPUT_WIDTH, agc.INPUT_HEIGHT),
        "homography": homography,
        "token_labels": labels,
        "current_x": player_x,
        "current_y": player_y,
    }


def synthetic_box(field_x, field_y):
    cx = field_x * _SCALE + _OFFSET
    cy = field_y * _SCALE + _OFFSET
    return (cx - 1.0, cy - 1.0, cx + 1.0, cy + 1.0)
