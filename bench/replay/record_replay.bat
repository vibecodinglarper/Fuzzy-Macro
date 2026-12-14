@echo off
rem Turn AI Gather replay recording on or off (double-click to toggle). Recordings go to
rem src\data\user\fuzzy_ai_replays\. Takes effect from the next gather.
set "USERDIR=%~dp0..\..\src\data\user"
if not exist "%USERDIR%" mkdir "%USERDIR%"
if exist "%USERDIR%\record_replay.json" (
    del "%USERDIR%\record_replay.json"
    echo Replay recording is now OFF.
) else (
    echo {"fps": 3, "format": "jpg", "jpg_quality": 90, "crop": true}> "%USERDIR%\record_replay.json"
    echo Replay recording is now ON. Recordings go to src\data\user\fuzzy_ai_replays\
)
pause
