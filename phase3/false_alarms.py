"""False alarms two ways, by filing and by individual flag, from the judged list of flags (PHASE3.md, "How held-out flags are judged").

    python -m phase3.false_alarms        the tuning set, all three versions
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter

from .choose import HERE
from .tune import OUT

REAL, OURS, CANT_TELL = "real", "our mistake", "can't tell"
CONTRADICT, CHANGED = "numbers contradict each other", "changed with no note found"
JUDGED = HERE / "flags-tuning-each.csv"
VERSIONS = ("checks-v1", "checks-v2", "checks-v3")


def kind_of(check: int) -> str:
    """Checks 1 to 4 compare numbers inside one filing. Check 5 compares with last year's filing, which is weaker evidence."""
    return CHANGED if int(check) == 5 else CONTRADICT


def key(f: dict) -> tuple:
    return f["company"], str(f["check"]), f["line"], f["period"], str(f["number"])


def flags(rows: list[dict]) -> list[dict]:
    """Every comparison marked Needs review. `number` tells apart comparisons with the same line name and period."""
    out, seen = [], Counter()
    for r in rows:
        for x in r.get("results", []):
            for t in x["tests"]:
                if t["label"] == "Needs review":
                    k = (r["company"], x["check"], t["name"], t["period"])
                    seen[k] += 1
                    out.append({"company": r["company"], "check": x["check"], "line": t["name"], "period": t["period"], "number": seen[k],
                                "printed": t["printed"], "difference": t["difference"], "parts": t["parts"]})
    return out


def compared(rows: list[dict]) -> int:
    return sum(int(m[1]) for r in rows for x in r.get("results", []) if (m := re.match(r"\d+ of (\d+) comparisons match", x["summary"])))


def score(rows: list[dict], labels: dict[tuple, str]) -> dict:
    """A flag nobody judged real is a false alarm, so "can't tell" is one. A filing is a false alarm if none of its flags is real."""
    found = flags(rows)
    real = [f for f in found if labels.get(key(f)) == REAL]
    by_type = {k: [f for f in real if kind_of(f["check"]) == k] for k in (CONTRADICT, CHANGED)}
    flagged, with_real = {f["company"] for f in found}, {f["company"] for f in real}
    contradict = {f["company"] for f in by_type[CONTRADICT]}
    return {"filings": len(rows), "flagged": len(flagged), "contradict_filings": len(contradict), "changed_only_filings": len(with_real - contradict),
            "false_filings": len(flagged - with_real), "filings_with_a_false_flag": len({f["company"] for f in found if f not in real}),
            "flags": len(found), "contradict_flags": len(by_type[CONTRADICT]), "changed_flags": len(by_type[CHANGED]),
            "false_flags": len(found) - len(real), "cant_tell_flags": sum(labels.get(key(f)) == CANT_TELL for f in found), "comparisons": compared(rows)}


def text(tag: str, s: dict) -> list[str]:
    return [f"{tag}: {s['filings']} filings, {s['comparisons']} comparisons",
            f"  by filing: {s['flagged']} flagged = {s['contradict_filings']} with numbers that contradict each other, "
            f"{s['changed_only_filings']} only changed with no note found, {s['false_filings']} false alarms "
            f"({s['false_filings'] / s['filings']:.1%} of filings)",
            f"  by flag: {s['flags']} flags = {s['contradict_flags']} contradict, {s['changed_flags']} changed with no note, "
            f"{s['false_flags']} false alarms ({s['false_flags'] / max(s['flags'], 1):.0%} of flags, {1000 * s['false_flags'] / s['comparisons']:.1f} per 1,000 "
            f"comparisons; {s['cant_tell_flags']} of them can't tell), in {s['filings_with_a_false_flag']} filings"]


def judged(path=JUDGED) -> dict[tuple, str]:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if bad := {r["label"] for r in rows} - {REAL, OURS, CANT_TELL}:
        raise SystemExit(f"Unknown label: {bad}")
    return {key(r): r["label"] for r in rows}


def main() -> int:
    labels, lines = judged(), []
    for tag in VERSIONS:
        rows = json.loads((OUT / f"{tag}.json").read_text(encoding="utf-8"))["rows"]
        lines += text(tag, score([r for r in rows if r["set"] == "tuning"], labels))
    out = "\n".join(lines)
    (HERE / "false-alarms-tuning.txt").write_text(out + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
