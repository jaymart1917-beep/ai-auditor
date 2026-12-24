"""How many held-out filings the AI-only version runs on, and which (PHASE3.md, "How many held-out filings the AI gets").

    python -m phase3.ai_heldout

It reads the locked setup, the tuning timings and the committed company list. It opens no filing.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys

from . import plant
from .ai_retry import FILE, LOCKED
from .choose import HERE

LIST = HERE / "ai-heldout.csv"
CALLS = 3  # one unchanged and two planted errors for each filing
HOURS = 8.0  # one night, finished before the 8:30 AM pause
RECENT = 3  # the last filings timed, because the model's speed changes from day to day


def seconds(rows: list[dict]) -> float:
    """The average time of one call: over all filings or over the last ones, whichever is slower."""
    def mean(some):
        calls = [r[k]["seconds"] for r in some for k in ("unchanged", "planted")]
        return sum(calls) / len(calls)
    return max(mean(rows), mean(rows[-RECENT:]))


def how_many(each: float, filings: int = 108) -> int:
    return min(filings, int(HOURS * 3600 / (CALLS * each)))


def in_order(companies: list[dict]) -> list[dict]:
    """One company from every group before any group gives a second one. Groups and companies are in hash order."""
    def key(*parts):
        return hashlib.sha256(":".join([plant.SEED, "ai-heldout", *parts]).encode()).hexdigest()
    groups: dict[tuple, list[dict]] = {}
    for c in companies:
        groups.setdefault((c["industry"], c["filled_group"]), []).append(c)
    turn = {c["accession"]: n for g in groups.values() for n, c in enumerate(sorted(g, key=lambda c: key(c["accession"])))}
    return sorted(companies, key=lambda c: (turn[c["accession"]], key(c["industry"], c["filled_group"])))


def kinds(n: int) -> tuple[str, str]:
    """The two kinds of error for the nth filing, taking the 7 kinds in turn."""
    return plant.KINDS[2 * n % 7], plant.KINDS[(2 * n + 1) % 7]


def main() -> int:
    mode = json.loads(LOCKED.read_text(encoding="utf-8"))["locked_mode"]
    rows = [r for r in json.loads(FILE.read_text(encoding="utf-8"))["rows"] if r["mode"] == mode]
    with open(HERE / "companies.csv", encoding="utf-8") as f:
        companies = [c for c in csv.DictReader(f) if c["set"] == "held-out"]
    each = seconds(rows)
    n = how_many(each, len(companies))
    print(f"locked: {mode}, {each:.1f} s a call. All {len(companies)} filings: {len(companies) * CALLS} calls, {len(companies) * CALLS * each / 3600:.1f} hours")
    print(f"limit {HOURS:g} hours: {n} filings, {n * CALLS} calls, {n * CALLS * each / 3600:.1f} hours")
    with open(LIST, "w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["order", "industry", "group", "company", "accession", "error_1", "error_2"])
        for i, c in enumerate(in_order(companies)[:n]):
            out.writerow([i + 1, c["industry"], c["filled_group"], c["company"], c["accession"], *kinds(i)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
