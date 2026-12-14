"""Make a synthetic replay session, for tests and for trying the bench before real recordings exist.

python -m bench.replay.synth OUT_DIR [--seconds 120] [--seed 1]

Tokens spawn in a round field and expire; a recorded player chases them with Fuzzy's own picker
at a fixed speed. Detections go through the real homography and crop, so the session looks like
one the macro wrote (minus frames).
"""

from __future__ import annotations

import argparse
import json
import math
import random

from modules.misc import ai_gather_common as agc
from modules.misc import replay_log

from bench.replay import geometry
from bench.replay.pickers import FuzzyPicker

SPAWN_TABLE = [
    ("Blue Boost", 6), ("Haste", 8), ("Focus", 6), ("Melody", 5), ("Baby Love", 3),
    ("Inspire Token", 2), ("Token Link", 1), ("Pollen Haze", 3), ("Pulse", 4), ("Bomb", 6),
    ("Blue Bomb Sync", 4), ("Treat", 6), ("Blueberry", 4), ("Red Boost", 3), ("Smiley", 4),
]


def make_session(out_dir, seconds=120.0, seed=1, scan_hz=10.0, speed=5.0, spawn_per_s=1.2, field_radius=6.0, view_radius=7.0):
    rng = random.Random(seed)
    capture = {"width": agc.ROBLOX_VIEWPORT_WIDTH, "height": agc.ROBLOX_VIEWPORT_HEIGHT}
    crop = agc.token_crop_for_capture(capture)["rect"]
    homography = agc.compute_homography(capture["width"], capture["height"])
    picker = FuzzyPicker({"width": 5, "size": 1.0})
    labels = picker.labels
    class_ids = picker.class_ids
    runtime = {
        "capture": capture,
        "token_crop": crop,
        "homography": homography,
        "token_model_label": "Synthetic",
        "token_model_kind": "synthetic",
        "token_labels": labels,
        "replay_prefix": "synthetic",
    }
    pattern = {"width": 5, "size": 1.0, "LABELS_TOKENS": labels, "IGNORED_TOKENS": set(), "PREFERRED_TOKENS": {}}
    session = replay_log.ReplaySession(runtime, {"fps": 0.1, "format": "jpg", "jpg_quality": 95}, pattern, root=out_dir)

    names = [name for name, _ in SPAWN_TABLE]
    weights = [w for _, w in SPAWN_TABLE]
    tokens = []  # dicts: name, x, y, born, dies
    collected = []
    x = y = 0.0
    t0 = 1_700_000_000.0
    dt = 1.0 / scan_hz
    steps = int(seconds * scan_hz)
    for i in range(steps):
        t = t0 + i * dt
        for _ in range(_poisson(rng, spawn_per_s * dt)):
            r = field_radius * math.sqrt(rng.random())
            a = rng.random() * 2 * math.pi
            tokens.append({"name": rng.choices(names, weights)[0], "x": r * math.cos(a), "y": r * math.sin(a), "born": t, "dies": t + rng.uniform(4.0, 10.0)})
        tokens = [tok for tok in tokens if tok["dies"] > t]

        detections = []
        cands = []
        for tok in tokens:
            tx, ty = tok["x"] - x, tok["y"] - y
            if math.hypot(tx, ty) > view_radius:
                continue
            box = geometry.offset_to_box(runtime, tx, ty)
            if box[0] < 0 or box[1] < 0 or box[2] > agc.INPUT_WIDTH or box[3] > agc.INPUT_HEIGHT:
                continue
            conf = round(rng.uniform(0.45, 0.98), 3)
            detections.append({"box": [round(v, 2) for v in box], "class_id": class_ids[tok["name"]], "confidence": conf, "name": tok["name"]})
            cands.append((box, class_ids[tok["name"]], conf))

        rt = dict(runtime, current_x=x, current_y=y)
        target = picker._find_best(rt, cands) if cands else None
        session.scan_count += 1
        session.event({
            "type": "scan", "t": t, "frame_t": t, "frame": None, "detections": detections,
            "target": replay_log.jsonable(target), "pos": [x, y], "movement_count": i,
            "timing_ms": {"inference": rng.gauss(45.0, 6.0), "total": rng.gauss(60.0, 8.0)},
        })

        if target:
            tx, ty = target["tx"], target["ty"]
            dist = math.hypot(tx, ty)
            step = min(dist, speed * dt)
            if step > 1e-6:
                mx, my = tx / dist * step, ty / dist * step
                session.event({"type": "move", "t0": t, "t1": t + step / speed, "tx": mx, "ty": my,
                               "segments": [], "pos_before": [x, y], "pos_after": [x + mx, y + my], "moved": True})
                x += mx
                y += my
        picked = [tok for tok in tokens if math.hypot(tok["x"] - x, tok["y"] - y) <= 0.9]
        collected.extend(tok["name"] for tok in picked)
        tokens = [tok for tok in tokens if math.hypot(tok["x"] - x, tok["y"] - y) > 0.9]
    session.close()
    with open(session.path / "synthetic_truth.json", "w", encoding="utf-8") as handle:
        json.dump({"collected": collected, "seconds": seconds, "seed": seed}, handle)
    return session.path


def _poisson(rng, lam):
    count = 0
    limit = math.exp(-lam)
    product = rng.random()
    while product > limit:
        count += 1
        product *= rng.random()
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_dir")
    parser.add_argument("--seconds", type=float, default=120.0)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    print(make_session(args.out_dir, seconds=args.seconds, seed=args.seed))


if __name__ == "__main__":
    main()

