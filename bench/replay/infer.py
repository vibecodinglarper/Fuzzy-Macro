"""Re-run a detection model on recorded frames with each inference backend and compare them.

    python -m bench.replay.infer <session, folder of sessions, or folder of images>
        [--model token_detection_standard.onnx] [--backend opencv --backend directml]
        [--limit 200] [--threshold 0.3] [--clients 2]

Prints ms per frame (and FPS) for each backend, and how far each backend's raw output and
detections are from the first backend's. --synthetic N uses N random frames when there are no
recordings yet (timings are real; random frames give few detections to compare).
--clients N also runs N copies of the model at once on the GPU, like N Roblox clients sharing it.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

BACKENDS = ("opencv", "ort-cpu", "directml")
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp")


def model_path(name):
    path = Path(name)
    return path if path.exists() else SRC / "data" / "models" / name


def input_size(path):
    """(width, height) the model takes, read from the graph."""
    import onnxruntime as ort

    shape = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"]).get_inputs()[0].shape
    height, width = shape[2], shape[3]
    if not isinstance(width, int) or not isinstance(height, int):
        from modules.misc import ai_gather_common as agc

        return agc.INPUT_WIDTH, agc.INPUT_HEIGHT
    return width, height


def load(backend, path):
    """(net, head) the way ai_gather_common.load_onnx_model would load it for this backend."""
    from modules.misc import ai_gather_common as agc
    from modules.misc import ort_backend

    if backend == "opencv":
        import cv2

        net = cv2.dnn.readNetFromONNX(str(path))
    elif backend == "ort-cpu":
        net = ort_backend.OrtNet(path, max_fps=0, providers=["CPUExecutionProvider"])
    elif backend == "directml":
        net = ort_backend.OrtNet(path, max_fps=0)
        if not net.on_gpu:
            raise RuntimeError("DirectML did not start (is onnxruntime-directml installed?)")
    else:
        raise ValueError(backend)
    layers = net.getLayerNames()
    head = agc.ONNX_END2END_HEAD if any("TopK" in n for n in layers) and agc.ONNX_END2END_HEAD in layers else None
    return net, head


def preprocess(frame, width, height):
    """What fuzzy_ai_gather does to a token crop for the opencv_onnx path."""
    import cv2

    if frame.shape[1] != width or frame.shape[0] != height:
        frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGRA2RGB if frame.shape[2] == 4 else cv2.COLOR_BGR2RGB)
    return np.expand_dims(np.transpose(rgb.astype(np.float32) / 255.0, (2, 0, 1)), 0)


def decode(output, head, threshold):
    from modules.misc import ai_gather_common as agc

    return agc.postprocess_head([output], threshold) if head else agc.postprocess([output], threshold)


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def match(reference, other, min_iou=0.5):
    """(matched, only in reference, only in other, mean |conf diff| of matches): greedy, same class."""
    used = set()
    matched = 0
    conf_diffs = []
    for box, cls, conf in sorted(reference, key=lambda d: -d[2]):
        best, best_iou = None, min_iou
        for j, (obox, ocls, _) in enumerate(other):
            if j in used or ocls != cls:
                continue
            value = iou(box, obox)
            if value >= best_iou:
                best, best_iou = j, value
        if best is not None:
            used.add(best)
            matched += 1
            conf_diffs.append(abs(conf - other[best][2]))
    return matched, len(reference) - matched, len(other) - len(used), (statistics.mean(conf_diffs) if conf_diffs else 0.0)


def load_frames(path, limit, synthetic, size):
    if synthetic:
        rng = np.random.default_rng(0)
        return [rng.integers(0, 256, (size[1], size[0], 3), dtype=np.uint8) for _ in range(synthetic)], "random frames"
    import cv2
    from bench.replay.load import Session, find_sessions

    path = Path(path)
    frames = []
    sessions = find_sessions(path) if path.is_dir() else []
    if sessions:
        for session_path in sessions:
            session = Session(session_path)
            for scan in session.scans:
                frame = session.load_frame(scan)
                if frame is not None:
                    frames.append(frame)
                if len(frames) >= limit:
                    return frames, f"{len(sessions)} session(s)"
        return frames, f"{len(sessions)} session(s)"
    for image in sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES):
        frame = cv2.imread(str(image))
        if frame is not None:
            frames.append(frame)
        if len(frames) >= limit:
            break
    return frames, "image folder"


def run_backend(backend, path, blobs, threshold):
    net, head = load(backend, path)
    net.setInput(blobs[0])
    net.forward(head) if head else net.forward()  # warm-up (DirectML compiles on the first run)
    times, outputs, detections = [], [], []
    for blob in blobs:
        start = time.perf_counter()
        net.setInput(blob)
        output = net.forward(head) if head else net.forward()
        times.append((time.perf_counter() - start) * 1000.0)
        outputs.append(np.asarray(output))
        detections.append(decode(output, head, threshold))
    return times, outputs, detections


def _client(path, blob, start_at, seconds, results, index):
    net = load("directml", path)[0]
    net.setInput(blob)
    net.forward()
    while time.time() < start_at:
        time.sleep(0.01)
    count = 0
    stop = start_at + seconds
    while time.time() < stop:
        net.setInput(blob)
        net.forward()
        count += 1
    results[index] = count / seconds


def run_clients(path, blob, clients, seconds=10.0):
    """Runs per second each of `clients` processes gets while all use the GPU at once.

    Each Roblox client has its own macro process, so this uses processes, not threads.
    """
    import multiprocessing

    with multiprocessing.Manager() as manager:
        results = manager.list([0.0] * clients)
        start_at = time.time() + 15.0  # time for every process to load the model first
        workers = [
            multiprocessing.Process(target=_client, args=(str(path), blob, start_at, seconds, results, i))
            for i in range(clients)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        return list(results)


def run_threads(path, blob, threads_n, seconds=5.0):
    """Runs per second for `threads_n` DirectML models in one process (they take turns on the GPU)."""
    nets = [load("directml", path)[0] for _ in range(threads_n)]
    counts = [0] * threads_n
    errors = []
    stop = time.perf_counter() + seconds

    def worker(i):
        try:
            nets[i].setInput(blob)
            while time.perf_counter() < stop:
                nets[i].forward()
                counts[i] += 1
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(threads_n)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if errors:
        raise errors[0]
    return [count / seconds for count in counts]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", nargs="?", default=None, help="replay session, folder of sessions, or folder of images")
    parser.add_argument("--model", default="token_detection_standard.onnx", help="model file name in src/data/models, or a path")
    parser.add_argument("--backend", action="append", choices=BACKENDS, help="repeat to compare; the first is the reference (default: opencv, directml)")
    parser.add_argument("--limit", type=int, default=200, help="most frames to use (default 200)")
    parser.add_argument("--threshold", type=float, default=0.3, help="confidence threshold for detections (default 0.3)")
    parser.add_argument("--synthetic", type=int, default=0, help="use N random frames instead of recordings")
    parser.add_argument("--clients", type=int, default=0, help="also time N DirectML copies running at once")
    args = parser.parse_args(argv)
    if not args.path and not args.synthetic:
        parser.error("give a recordings path, or --synthetic N")

    path = model_path(args.model)
    if not path.exists():
        parser.error(f"model not found: {path}")
    size = input_size(path)
    frames, source = load_frames(args.path, args.limit, args.synthetic, size)
    if not frames:
        parser.error(f"no frames found in {args.path}")
    blobs = [preprocess(frame, *size) for frame in frames]
    backends = args.backend or ["opencv", "directml"]
    print(f"{path.name}: {len(blobs)} frames from {source}, input {size[0]}x{size[1]}, threshold {args.threshold}")

    reference = None
    for backend in backends:
        try:
            times, outputs, detections = run_backend(backend, path, blobs, args.threshold)
        except Exception as exc:
            print(f"  {backend:<9} failed: {exc}")
            continue
        mean = statistics.mean(times)
        p95 = sorted(times)[max(0, int(0.95 * len(times)) - 1)]
        line = f"  {backend:<9} {mean:7.1f} ms/frame (p95 {p95:.1f}), {1000.0 / mean:5.1f} FPS, {sum(map(len, detections)) / len(detections):.2f} detections/frame"
        if reference is None:
            reference = (backend, outputs, detections)
            print(line + "  [reference]")
            continue
        diff = max(float(np.max(np.abs(a - b))) if a.shape == b.shape else float("inf") for a, b in zip(reference[1], outputs))
        totals = [match(r, o) for r, o in zip(reference[2], detections)]
        matched = sum(t[0] for t in totals)
        only_ref = sum(t[1] for t in totals)
        only_new = sum(t[2] for t in totals)
        conf = statistics.mean(t[3] for t in totals)
        print(line)
        print(
            f"            vs {reference[0]}: max raw diff {diff:.4f}; detections matched {matched}, "
            f"only in {reference[0]} {only_ref}, only in {backend} {only_new}; mean conf diff {conf:.4f}"
        )

    if args.clients:
        rates = run_clients(path, blobs[0], args.clients)
        print(f"  {args.clients} DirectML clients (processes) at once: " + ", ".join(f"{rate:.1f}" for rate in rates) + " runs/s each")
        rates = run_threads(path, blobs[0], 2)
        print("  2 DirectML models in one process (threads): " + ", ".join(f"{rate:.1f}" for rate in rates) + " runs/s each")


if __name__ == "__main__":
    main()
