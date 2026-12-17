"""Gets the player back into the private server with a hive claimed. The runner starts it with --rejoin.

  python rejoin.py <result.json> [--if-disconnected]      with the checkout's src/ as the working directory
  python rejoin.py <result.json> --public 6               a public server, hive 6 if it is free and otherwise one near it
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import session as lab_session


def disconnected(macro):
    """Roblox's "Disconnected" box is up, looked for where the macro's own watcher does."""
    from modules.screen.imageSearch import locateImageOnScreen

    window = macro.robloxWindow
    window.setRobloxWindowBounds()
    return bool(locateImageOnScreen(macro.adjustImage("./images/menu", "disconnect"), window.mx + window.mw / 3,
                                    window.my + window.mh / 2.8, window.mw / 2.3, window.mh / 5, 0.7))


def rejoin(session, only_if_disconnected=False, public_hive=None):
    macro = session.macro
    if public_hive:
        macro.setdat.update(preferred_hive_slot=public_hive, private_server_link="", hive_claim_method="detect")
        done = bool(macro.rejoin("Joining a public server for the route lab", usePrivateServer=False))
        return {"rejoined": done, "why": "" if done else "no public server could be joined", "hive": macro.setdat["hive_number"]}
    if only_if_disconnected and not session.apps.robloxWindowGone() and not disconnected(macro):
        return {"rejoined": False, "why": "still connected"}
    if not str(macro.setdat.get("private_server_link") or "").strip():
        return {"rejoined": False, "why": "no private server link in the settings"}
    done = bool(macro.rejoin("Rejoining for the route lab", allowPublicFallback=False))
    return {"rejoined": done, "why": "" if done else "the private server couldn't be joined", "hive": macro.setdat["hive_number"]}


def main(result, *options):
    lab_session.put_source_first()
    from pynput import keyboard

    try:
        with lab_session.open_session(start=False) as session:
            # The focus guard stays off: Roblox closes and opens again here. F3 still stops it.
            keyboard.Listener(on_press=lambda key: session.stop("F3") if key == keyboard.Key.f3 else None, daemon=True).start()
            answer = rejoin(session, "--if-disconnected" in options, int(options[1]) if options[:1] == ("--public",) else None)
            answer["stopped"] = not session.run.value
    except lab_session.NotReady as why:
        answer = {"rejoined": False, "why": str(why)}
    print(answer, flush=True)
    Path(result).write_text(json.dumps(answer), encoding="utf-8")
    return 0


if __name__ == "__main__":
    code = main(*sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)
