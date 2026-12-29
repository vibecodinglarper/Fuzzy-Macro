# Account rotation (Windows)

Plays Bee Swarm accounts one after another with Fuzzy Macro, and restarts Fuzzy when it freezes or closes.
One account plays at a time: Fuzzy uses the real mouse and keyboard and closes every Roblox when it rejoins.

## Setup

1. Give every account its own Fuzzy folder and profile, with a private server link.
2. Sign every account in to the Roblox app through its account switcher.
3. Copy `rotation.example.json` to `rotation.json` and fill it in. `hours` is the length of a turn.
4. `switch_steps` holds the words to click in the Roblox app to change account, in order. `{name}` is the account.
   With one account it isn't used.
5. Run `python rotate.py check`.

## Use

`python rotate.py run`, `stop` and `status`, on the signed-in desktop. `rotation.log` holds what happened and
`logs/` what each Fuzzy printed.

## Safety

- It won't start while Roblox or Fuzzy is open, or when the PC was used in the last 5 minutes.
- Fuzzy starts only after Roblox's log shows the right account joined. Any other account ends the rotation.
- Stopping Fuzzy by hand ends the rotation too.
- More than 2 restarts in 2 hours set an account aside. A silent log counts as frozen after 25 minutes.
- Alerts go to the account's own Discord webhook.
