#!/bin/sh
# Turn AI Gather replay recording on or off (double-click to toggle). Recordings go to
# src/data/user/fuzzy_ai_replays/. Takes effect from the next gather.
cd "$(dirname "$0")/../../src/data/user" 2>/dev/null || { mkdir -p "$(dirname "$0")/../../src/data/user" && cd "$(dirname "$0")/../../src/data/user"; }
if [ -f record_replay.json ]; then
    rm record_replay.json
    echo "Replay recording is now OFF."
else
    printf '{"fps": 3, "format": "jpg", "jpg_quality": 90, "crop": true}\n' > record_replay.json
    echo "Replay recording is now ON. Recordings go to src/data/user/fuzzy_ai_replays/"
fi
