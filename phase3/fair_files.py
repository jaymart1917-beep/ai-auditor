"""Downloads the fair test's filings, and is the only reader that can open them.

    python -m phase3.fair_files        run by download-fair-filings.cmd. It only saves files, and it can be run again to continue
"""
from __future__ import annotations

import csv
import re
import sqlite3
import sys
import time
import traceback
from datetime import datetime

from auditor.edgar import Edgar, EdgarError, load_contact

from . import fair, filings, heldout
from .choose import FilingList
from .fair_list import EMAIL
from .filing_list import ZIP, NotEnoughSpace

LOG = fair.DATA / "fair-filings-log.txt"


class FairOnly(Edgar):
    """The saved files, with every filing outside the fair test locked. It can't be built before the project owner approves the run."""

    def __init__(self):
        file = fair.FAIR.file("approved.json")
        if not file.exists() or heldout.read(file).get("approved") is not True:
            raise SystemExit("STOPPED: the fair test's filings are closed. The project owner hasn't approved the run")
        super().__init__(offline=True)
        self.allowed = {x["accession"].replace("-", "") for x in heldout.read(fair.FAIR.manifest)}

    def get(self, url, max_age=None):
        found = re.search(r"/Archives/edgar/data/\d+/(\d{18})/", url)
        if found and found[1] not in self.allowed:
            raise SystemExit(f"STOPPED: this filing isn't in the fair test: {url}")
        return super().get(url, max_age)


def wanted(listing: FilingList) -> list[tuple]:
    with open(fair.FAIR.list, encoding="utf-8") as f:
        return [(fair.FAIR.set, role, filings._filing(listing, int(r["cik"]), r["company"], r[key]))
                for r in csv.DictReader(f) for role, key in (("10-K", "accession"), ("year before", "prior_accession"))]


def main() -> int:
    with open(LOG, "a", encoding="utf-8") as file:
        def log(text=""):
            text = EMAIL.sub("[email]", text)
            print(text, flush=True)
            print(text, file=file, flush=True)
        log(f"\n==== {datetime.now():%Y-%m-%d %H:%M:%S}")
        if heldout.git("status", "--porcelain", "--", "phase3", "auditor", "FAIRTEST.md"):
            log("STOPPED: the test program has changes that aren't committed. Nothing was downloaded.")
            return 1
        started, kept = time.time(), filings.MANIFEST
        filings.MANIFEST = fair.FAIR.manifest  # the first test's list of filings stays as it is
        try:
            problems = filings.run(Edgar(load_contact()), wanted(FilingList(ZIP)), log)
        except (EdgarError, NotEnoughSpace, OSError, sqlite3.Error) as e:
            log(f"\nSTOPPED: {e}\nWhat was downloaded is kept. Run this again to continue.")
            return 1
        except Exception:
            log(f"\nPROBLEM: the program has a mistake in it. What was downloaded is kept. The details are saved in {LOG}\n\n{traceback.format_exc()}")
            return 1
        finally:
            filings.MANIFEST = kept
        log(f"\nFINISHED in {(time.time() - started) / 60:.0f} minutes with {problems} problems. No check was run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
