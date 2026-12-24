"""Counts what the added checks give on the 72 tuning filings and the first 10 companies. Never opens a held-out filing.

    python -m extra.measure RESULTS.json [seconds]      continues where it stopped, then prints the totals
"""
from __future__ import annotations

import json
import sys
import time
from collections import Counter
from pathlib import Path

from auditor.download import COMPANIES
from auditor.edgar import Edgar
from auditor.statements import load
from phase3.tune import TuningOnly, filing, tuning

from .run import TITLES, added_checks


def jobs():
    """(set, company, function that loads its newest 10-K)"""
    edgar, ten = TuningOnly(), Edgar(offline=True)
    for c in tuning():
        if c["set"] == "tuning":
            yield "tuning", c["company"], lambda c=c: load(edgar, filing(edgar, c["10-K"]))
    for t in COMPANIES:
        yield "first 10", t, lambda t=t: load(ten, ten.annual_reports(t, 1)[0])


def _row(report, test) -> dict:
    parts = [{"label": p.label, "value": str(p.fact.value), "link": report.link(p.fact)} for p in test.parts]
    return {"name": test.name, "label": test.label, "note": test.note, "period": str(test.period.end) if test.period else "",
            "printed": str(test.printed.fact.value) if test.printed else "", "said": test.printed.label if test.printed else "",
            "link": test.evidence[0].url if test.evidence else report.link(test.printed.fact) if test.printed else "", "parts": parts}


def one(report) -> dict:
    out = {}
    for r in added_checks(report):
        out[str(r.number)] = {"label": r.label, "counts": dict(Counter(t.label for t in r.tests)),
                              "why": dict(Counter(t.note for t in r.tests if t.label == "Couldn't check")),
                              "shown": [_row(report, t) for t in r.tests if t.label in ("Needs review", "Worth a look")]}
    return out


def totals(rows: dict) -> list[str]:
    lines = []
    for group in ("tuning", "first 10"):
        mine = [r for r in rows.values() if r["set"] == group]
        lines.append(f"{group}: {len(mine)} filings, {sum('error' in r for r in mine)} couldn't be read")
        read = [r["checks"] for r in mine if "error" not in r]
        for n, title in TITLES.items():
            by_test, by_filing = Counter(), Counter(c[str(n)]["label"] for c in read)
            for c in read:
                by_test.update(c[str(n)]["counts"])
            compared = sum(by_test.values()) - by_test["Couldn't check"]
            lines.append(f"  {n}. {title}: {compared} compared; " + ", ".join(f"{v} {k}" for k, v in by_test.most_common())
                         + " | filings: " + ", ".join(f"{v} {k}" for k, v in by_filing.most_common()))
    return lines


def main(path: str, seconds: str = "50") -> int:
    started, saved = time.time(), Path(path)
    rows = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else {}
    for group, company, get in jobs():
        if f"{group}: {company}" in rows:
            continue
        if time.time() - started > float(seconds):
            print("Not finished. Run it again to continue.")
            break
        try:
            rows[f"{group}: {company}"] = {"set": group, "checks": one(get())}
        except Exception as e:  # counted, never skipped silently
            rows[f"{group}: {company}"] = {"set": group, "error": f"{type(e).__name__}: {e}"}
        saved.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print("\n".join(totals(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
