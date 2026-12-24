"""Could the five checks have seen a real correction? Decided from the original and corrected numbers alone, before any check runs.

An error that is carried through every line still adds up, so no arithmetic check can see it. If the corrections to a total
and to its parts don't match each other, the original couldn't have added up, so it is within what the checks test.

    python -m phase3.groups      (tuning filings only)
"""
from __future__ import annotations

import csv
from decimal import Decimal

from auditor.checks import NET_INCOME
from auditor.statements import load
from auditor.xbrl import parse_calculations

from .choose import HERE
from .tune import TuningOnly, filing, tuning

WITHIN, OUTSIDE, CANT = "within", "outside", "couldn't check"


def moves(original, corrected) -> tuple[dict, dict]:
    """{(statement, line, period): change} for lines both filings print, and each line's rounding."""
    new = {s.kind: s for s in corrected.statements}
    change, slack = {}, {}
    for st in original.statements:
        for row in st.rows:
            for i, was in enumerate(row.cells):
                if not was or row.dims or was.unit != "USD" or st.kind not in new or st.columns[i] not in new[st.kind].columns:
                    continue
                now = new[st.kind].find(row.concept, new[st.kind].columns.index(st.columns[i]), closing=True)
                was = st.find(row.concept, i, closing=True)
                if now:
                    key = (st.kind, row.concept, st.columns[i].end)
                    change[key] = now.value - was.value
                    slack[key] = sum(Decimal(10) ** -int(f.decimals) / 2 if f.decimals not in (None, "INF") else Decimal("0.5") for f in (now, was))
    return change, slack


def same_lines(original, corrected, total: tuple, parts: list) -> bool:
    """True if both filings print the same parts of a total. A line added or dropped by the correction hides where the change went."""
    printed = []
    for report in (original, corrected):
        st = next((s for s in report.statements if s.kind == total[0]), None)
        rule = parse_calculations(report.package.calculations).get(st.role, {}).get(total[1]) if st else None
        concepts = {c for c, _ in rule} if rule else {k[1] for _, k in parts}
        columns = [i for i, c in enumerate(st.columns) if c.end == total[2]] if st else []
        printed.append({r.concept for r in st.rows if r.concept in concepts and any(r.cells[i] for i in columns)} if columns else None)
    return printed[0] is not None and printed[0] == printed[1]


def group(original, corrected) -> tuple[str, str]:
    change, slack = moves(original, corrected)
    moved = {k for k, v in change.items() if abs(v) > slack[k]}
    if not moved:
        return CANT, "The changed numbers aren't on lines both filings print the same way"
    relations = []  # (name, total, [(weight, part)])
    ends = {(k, e) for k, _, e in change}
    for kind, end in ends:
        relations.append(("total assets = total liabilities and equity", (kind, "us-gaap_Assets", end),
                          [(1, (kind, "us-gaap_LiabilitiesAndStockholdersEquity", end))]))
        st = next(s for s in original.statements if s.kind == kind)
        for total, parts in parse_calculations(original.package.calculations).get(st.role, {}).items():
            relations.append((f"{kind}: {st.label(total)}", (kind, total, end), [(w, (kind, c, end)) for c, w in parts]))
        for c in NET_INCOME:
            relations.append(("net income on both statements", ("income", c, end), [(1, ("cashflow", c, end))]))
    tested = set()
    for name, total, parts in relations:
        printed = [(w, k) for w, k in parts if k in change]
        if total not in change or not printed or not same_lines(original, corrected, total, parts):
            continue
        keys = {total, *(k for _, k in printed)}
        tested |= keys
        gap = change[total] - sum(w * change[k] for w, k in printed)
        if keys & moved and abs(gap) > sum(slack[k] for k in keys):
            return WITHIN, f"{name} ({total[2]}): the corrections differ by {gap:,.0f}"
    if not moved & tested:
        return CANT, "No total and its parts could be compared across the two filings"
    return OUTSIDE, "The corrections to totals and their parts match, so the wrong numbers added up"


def decide(edgar, company: dict, label: str) -> tuple[str, str]:
    """(group, why). Only a filing already labelled a real correction gets a group."""
    if label != "real correction":
        return "", "Not counted: " + label
    try:
        return group(load(edgar, filing(edgar, company["10-K"])), load(edgar, filing(edgar, company["correction"])))
    except (OSError, MemoryError):
        raise  # the computer's problem, not the filing's
    except Exception as e:
        return CANT, f"{type(e).__name__}: {e}"


def main() -> None:
    edgar, out = TuningOnly(), []
    with open(HERE / "labels.csv", encoding="utf-8") as f:
        labels = {r["original"]: r for r in csv.DictReader(f) if r["set"] == "tuning"}
    for c in tuning():
        if c["set"] != "tuning, corrected":
            continue
        label = labels[c["10-K"]["accession"]]
        found, why = decide(edgar, c, label["label"])
        out.append({"company": c["company"], "label": label["label"], "changed_only_before_notice": label["changed_only_before_notice"],
                    "group": found, "why": why})
        print(f"{c['company'][:34]:35} {label['label']:17} {found:15} {why}")
    with open(HERE / "groups-tuning.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    main()
