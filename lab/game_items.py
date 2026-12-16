"""lab/game.py for a job that may use up items: the amounts in its "items", for the whole job, and nothing else."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import game
import session as lab_session


class BudgetAttempts(game.Attempts):
    def __init__(self, session, results, test):
        use = session.macro.useItemInInventory
        super().__init__(session, results, test)
        self.budget = session.macro.useItemInInventory = lab_session.ItemBudget(use, lab_session.read_json(Path(results) / "job.json")["items"], results)

    def run(self, number):
        self.budget.refused, before = None, dict(self.budget.spent)
        row = super().run(number)
        row["items"] = {name: count - before.get(name, 0) for name, count in self.budget.spent.items() if count > before.get(name, 0)}
        if self.budget.refused and row["outcome"] == game.FAIL:
            row.update(outcome=game.SETUP, seen=f"the agreed amount of {self.budget.refused} is used up")
        return row


if __name__ == "__main__":
    game.Attempts = BudgetAttempts
    code = game.main(*sys.argv[1:])
    sys.stdout.flush()
    os._exit(code)
