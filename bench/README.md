# AI Gather replay bench

Records what Fuzzy's AI Gather sees and does, then replays it offline to compare target pickers, with no game running.

## 1. Record (Windows or Mac)
- Double-click `bench/replay/record_replay.bat` (Windows) or `record_replay.command` (Mac). Each double-click turns recording on or off.
- Run AI Gather as usual. Each gather writes a folder to `src/data/user/fuzzy_ai_replays/`:
  - `meta.json`
  - `events.jsonl`
  - `frames/`: raw frames at 3 fps, JPEG quality 90, cut to the token crop the model reads (`meta.json` "frame_origin" says where it sat on screen; `"crop": false` keeps the whole screen). About 1–2 GB per hour.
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
- **station s:** seconds spent standing in a station. Mark Stations, Blooms and targets are places to stand in, not pickups: Fuzzy walks into one and stays. The value table can pay for that time under `stations_per_s`.
- **walked / wasted:** tiles walked, and tiles spent on targets that expired or were dropped.
- **same pick:** how often the policy picks the target the recording picked, on the recorded scans.
- **sim bias:** how far the simulated Fuzzy run's token count is from the recorded run's. The recorded count is every token the real player's walk passed over, or that was last seen under the player. The simulator only sees tokens the real player's camera saw, and assumes lifetimes past that. On the first real recording (Pine Tree, 3 minutes) the bias was 0%, but only because walks there overshot 1.37x, which put the recorded positions off. On later runs whose walks were accurate it was +60% to +100%, under every tracking setting tried. So the simulator is optimistic: compare policies with each other, not with the recording.

**Every policy runs the macro's own picker code**, with the recording's field limits and ignored tokens:
- `fuzzy`: the picker as it was set in the recording.
- `blue`: the macro's "Blue token picker" (`BLUE` in `src/modules/misc/token_picker.py`).
- Any other profile: a YAML file in `bench/profiles/` with other weights for the blue picker. The weights are guesses.
- `--whole-field` runs each of them a second time, as `fuzzy+field` and so on, with "AI Gather uses the whole field" on.

On the first five Windows recordings, with `--visible-only --commit-moves`, the whole field was worth +15% token value (Blue Flower +44%, the others +8% to +17%) and the blue order nothing (0%). An earlier +19% for the blue picker came from a bench that let it leave the field.

### Sim experiments (why is the sim optimistic?)
`--visible-only` offers the picker only tracks the real camera saw in the latest scan (by default the sim keeps a token on offer until it expires). `--move-overhead auto` pauses at each new target for the median gap between recorded moves (or give seconds). Both are off by default. On a synthetic 4-minute session the default sim is +22% and `--visible-only` brings it to -1%; real recordings decide which one holds.

`--commit-moves` copies how the macro really moves: it finishes each walk before looking again, then stands still for `--move-overhead` (`auto` unless given). With `--visible-only`, the first Windows recording (Pine Tree, 3 minutes) goes from +67% to +17%. Use this pair to judge changes to the pause itself, e.g. `--commit-moves --visible-only --move-overhead 0.085`.

## Walk calibration (in the macro, not the bench)
`src/modules/misc/move_calibration.py` corrects AI Gather walks that go too far or too short.
- **How it measures:** Mark Stations stay put, so after each walk toward one, the next scan shows where the player really ended up.
- **When it corrects:** after 5 such walks, it scales walks by the measured ratio, using the median of the last 15 and clamped to 0.6–1.6.
- **What it prints:** a one-time line such as `[AI Gather] Walks toward Mark Stations go 1.38x the distance read from the screen...`. It doesn't touch the movespeed setting: on the Mac, travel walks landed right at the same setting, so the error is in AI Gather's distance reading.
- **Where it keeps its state:** `src/data/user/move_calibration.json`. Samples expire after 30 minutes, as a safeguard in case the ratio changes between sessions (not yet seen: the one live sample that suggested it ended 3 tiles to the side of its walk, and such samples are now left out). It starts over when the movespeed setting changes. Put `{"enabled": false}` there to turn it off.
- **In recordings:** each move event has a `scale` field.

## Measure walk accuracy
```
python -m bench.replay.walks <recordings>
```
For every walk toward a Mark Station that a later scan measured, this prints the leftover offset (along and across the walk) and the walk scale k, the same thing the macro's walk calibration learns. k above 1 means walks go too far. Walks that end more than 1 tile to the side of their station are listed but left out.

## Compare inference backends (GPU vs CPU)
```
python -m bench.replay.infer <recordings or a folder of images> --backend opencv --backend directml
python -m bench.replay.infer --synthetic 20 --model sprinkler_detection_standard.onnx --threshold 0.02
python -m bench.replay.infer --synthetic 5 --backend directml --clients 2
```
Re-runs a model (`--model`, default the token model) on recorded frames with each backend: `opencv` (OpenCV DNN, the old Windows path), `ort-cpu` and `directml` (ONNX Runtime on the GPU, `src/modules/misc/ort_backend.py`). It prints ms per frame, then how far each backend's raw output and detections are from the first one's. `--clients N` runs N processes on the GPU at once, like N Roblox clients each with its own macro. `--synthetic N` uses random frames: timings are real, but random frames give few detections to compare.

In the macro, **Config → Other → AI Inference** picks the backend (Auto / GPU / CPU) and the Max model FPS. On a Mac nothing changes: Core ML is used as before.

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
