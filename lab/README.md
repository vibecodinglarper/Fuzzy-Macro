# Route lab

Tests routes in the game on its own, so that changes can be written while earlier ones are being tried out.

- **Queue:** a folder of small jobs, each "run this route N times at this commit".
- **Runner:** a plain script. It checks out the commit in its own folder, plays the route, checks where the player ended
  up, and saves the result, a log and a picture per attempt. No Claude is involved.
- **Review:** only failures and comparisons need anyone's attention.

Commands run from the repository root with the macro's Python (`python` below).

## Add tests
```
python -m lab add "field:pine tree" --runs 10                           the current commit
python -m lab add "field:rose" "collect:treat_dispenser" --commit main fast-turns --runs 10
python -m lab add --all fasthome --runs 3 --priority 2                  every route of a kind
```
| Test | Passes when |
| --- | --- |
| `field:<field>` | the sprinkler goes down without "not in a field" |
| `home:<field>`, `fasthome:<field>` | "Make Honey" shows after walking home, the usual or the shorter way |
| `collect:<name>` | the dispenser's or booster's prompt shows |
| `mask:<mask>` | the shop's prompt shows |
| `reset` | the player is back at the hive |

Runs are split in batches of 5 that take turns between commits, so lag or a buff hits every version alike. A job that
fails its first three tries ends early. Commit first: uncommitted changes can't be tested.

## Run them
```
python -m lab run                            until the queue is empty
python -m lab run --minutes 60 --fill main   for an hour, testing main's least tested routes when the queue is empty
python -m lab run --forever                  wait for new jobs (for a PC that does nothing else)
```
**This takes over the keyboard and mouse.** F3 or switching to another window stops it and puts the job back in the
queue. Roblox has to be open with the hive claimed, and the macro stopped. If the hive isn't the one in the settings,
add `--hive N`.

The runner never presses E at a destination, converts, buys or uses items. Routes that use up items can't be queued.

## Look at the results
```
python -m lab report              success rates, worst first, with the folders of failed runs
python -m lab compare main fast-turns
python -m lab timing              where each route's seconds go, offline
```
"sure of" is the success rate the runs so far prove with 95% confidence: 3 out of 3 is only 53%, 50 out of 50 is 95%.
"setup" counts attempts where the route never got its turn (no cannon, no landing); they don't count against it.

## When a change may be merged
Route changes go on their own branch and are merged once `compare` says "better" over at least 10 runs of each. Changes
the game can't notice need only the tests.

## A second PC
Not set up yet. It needs the repository, the macro's Python, and `FUZZY_LAB_HOME` pointing at a shared folder. Branches have to
be pushed before they are queued. Still missing for unattended days: rejoining after a disconnect. The runner stops
when Roblox closes.

## Backups
`lab/backup.py` snapshots every checkout, unfinished work included. On mango's PC a copy in
`C:\Users\Otto\fuzzy-macro-backups` runs hourly from the Task Scheduler ("Fuzzy Macro code backup"). From that folder:
```
python backup.py list
python backup.py restore fuzzy-macro-fork/20261216-011905 C:\Users\Otto\restored
```
Restoring only ever writes to a new folder. Everything is kept for 3 days, then one a day for 30 days, then one a week.
Copy `lab/backup.py` there again after changing it.
