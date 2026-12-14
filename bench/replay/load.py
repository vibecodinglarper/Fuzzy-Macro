"""Read a replay session folder written by src/modules/misc/replay_log.py."""

from __future__ import annotations

import json
from pathlib import Path


class Session:
    def __init__(self, path):
        self.path = Path(path)
        with open(self.path / "meta.json", encoding="utf-8") as handle:
            self.meta = json.load(handle)
        self.events = []
        self.bad_lines = 0
        with open(self.path / "events.jsonl", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    self.events.append(json.loads(line))
                except ValueError:
                    # The last line can be cut off when the macro is killed mid-write.
                    self.bad_lines += 1

    def of_type(self, kind):
        return [event for event in self.events if event.get("type") == kind]

    @property
    def scans(self):
        return self.of_type("scan")

    @property
    def moves(self):
        return self.of_type("move")

    def frame_path(self, scan):
        name = scan.get("frame")
        return self.path / "frames" / name if name else None

    def load_frame(self, scan):
        import cv2

        path = self.frame_path(scan)
        return cv2.imread(str(path)) if path is not None and path.exists() else None


def find_sessions(path):
    """A session folder, or every session folder inside a folder of them, oldest first."""
    path = Path(path)
    if (path / "meta.json").exists():
        return [path]
    return sorted(p for p in path.iterdir() if (p / "meta.json").exists())
