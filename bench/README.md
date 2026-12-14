# AI Gather replay bench

Records what Fuzzy's AI Gather sees and does, then replays it offline to compare target pickers, with no game running.

## 1. Record (Windows or Mac)
- Double-click `bench/replay/record_replay.bat` (Windows) or `record_replay.command` (Mac). Each double-click turns recording on or off.
- Run AI Gather as usual. Each gather writes a folder to `src/data/user/fuzzy_ai_replays/`:
  - `meta.json`
  - `events.jsonl`
  - `frames/`: raw frames at 3 fps, JPEG quality 90, cut to the token crop the model reads (`meta.json` "frame_origin" says where it sat on screen; `"crop": false` keeps the whole screen). About 1.8 GB per hour.
- Change the frame rate or format in `src/data/user/record_replay.json`, e.g. `{"fps": 5, "format": "png", "crop": false}`.

## 2. Look at a recording
```
python -m bench.replay src/data/user/fuzzy_ai_replays
```
This prints scans/s, detections, inference ms (mean and p95), target changes, moves and dropped frames.

## 3. Compare pickers
```
python -m bench.replay <recordings> --profile blue --profile blue-greedy [--values values_blue]
```
Fuzzy's own picker is always included as `fuzzy`. It runs `_find_best_token` taken straight from `settings/defaults/patterns/fuzzy_ai_gather.py`, so the baseline follows upstream. Add `--no-fuzzy` to drop it.

The output has these columns:
- **value / tokens:** collected in a simulated run. Value comes from the value table (`bench/profiles/values_*.yaml`), which is shared by every policy.
- **walked / wasted:** tiles walked, and tiles spent on targets that expired or were dropped.
- **same pick:** how often the policy picks the target the recording picked, on the recorded scans.
- **sim bias:** how far the simulated Fuzzy run is from the recorded run. The simulator only sees tokens the real player's camera saw, and assumes lifetimes past that. Compare policies with each other, not with the recording.

Profiles are YAML files in `bench/profiles/`. The weights are starting guesses: tune them on recordings.

## Without recordings
```
python -m bench.replay.synth /tmp/synth --seconds 120
python -m bench.replay /tmp/synth --profile blue
```

## Tests
```
pip install pytest pyyaml
python -m pytest tests
```
