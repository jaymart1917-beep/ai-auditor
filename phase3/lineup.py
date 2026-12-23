"""Everything that needs the PC to itself, in order: the AI's one retry, then DQC on the tuning filings.

    python -m phase3.lineup

It waits for the forecaster and any loaded model, gives way when they need the PC, and continues from the last saved filing.
All of this project's code is loaded at the start, so later edits to the checks can't change a run that is under way.
"""
from __future__ import annotations

import sys
from datetime import datetime

from . import ai_retry, dqc_score, dqc_tune, turns

HOURS = 24
DQC = ("unchanged", "copies", "numbers", "corrected")


def dqc_step(what: str) -> int:
    if dqc_tune.main(what) == 2:  # it stopped early and saved what was finished
        raise turns.Yield(f"DQC {what} isn't finished")
    return 0


def main() -> int:
    steps = [("AI retry", ai_retry.main)] + [(f"DQC {w}", lambda w=w: dqc_step(w)) for w in DQC]
    for name, work in steps:
        print(f"== {name}, waiting since {datetime.now():%a %H:%M}", flush=True)
        if turns.until_done(work, HOURS * 60):
            return 1
        print(f"== {name} finished {datetime.now():%a %H:%M}", flush=True)
    return dqc_score.main()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except turns.Yield as e:
        sys.exit(f"Stopped: {e}")
