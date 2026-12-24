"""Puts the flags in order, by size and by confidence. All of it is code: the AI has no part, and ranking never changes a label.

Size compares the difference with total assets, revenue or net income. The cut-offs are common rules of thumb for what matters
to a reader (1% of assets or revenue, 5% of net income), not an auditor's judgement about this company.
Confidence starts from how often the same check's flags were real on the tuning set, and drops for signs of poor tagging.
Each flagged filing counts once, because one cause can raise many flags in a filing."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from auditor.checks import NET_INCOME, REVIEW, Result, Test, money
from auditor.statements import NAMES, Report

from .trends import base

JUDGED = Path(__file__).resolve().parent.parent / "phase3" / "flags-tuning-each.csv"
LEVEL = {3: "High", 2: "Medium", 1: "Low"}
SIZE = {3: "Large", 2: "Medium", 1: "Small", 0: "Not measured"}
BIG = {"total assets": Decimal("0.01"), "revenue": Decimal("0.01"), "net income": Decimal("0.05"), "the number itself": Decimal("0.05")}


@dataclass
class Ranked:
    check: int
    test: Test
    size: int  # 3 large, 2 medium, 1 small, 0 couldn't be measured
    confidence: int  # 3 high, 2 medium, 1 low
    weight: Decimal  # how many times the cut-off for "large"
    reason: str
    place: int = field(default=0)

    @property
    def points(self) -> int:
        return self.size + self.confidence


@dataclass
class Record:
    """How a check's flags on the tuning set were judged. Anything not judged real counts against the check."""
    real: int = 0
    flags: int = 0
    filings: int = 0
    share: Fraction = Fraction(1, 2)  # real share averaged over filings, pulled toward one half when there are few


def record(path: Path = JUDGED) -> dict[int, Record]:
    found: dict[int, dict[str, list[bool]]] = {}
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            found.setdefault(int(r["check"]), {}).setdefault(r["company"], []).append(r["label"] == "real")
    out = {}
    for check, filings in found.items():
        good = sum(Fraction(sum(labels), len(labels)) for labels in filings.values())
        every = [x for labels in filings.values() for x in labels]
        out[check] = Record(sum(every), len(every), len(filings), (good + 1) / (len(filings) + 2))
    return out


def measured(report: Report, check: int, test: Test) -> tuple[Decimal | None, str]:
    """The difference as a share of something the reader knows, and what that is."""
    if test.difference is None or test.printed is None:
        return None, ""
    gap = abs(test.difference)
    if test.printed.fact.unit != "USD":  # share counts and per-share amounts
        return (gap / abs(test.printed.fact.value), "the number itself") if test.printed.fact.value else (None, "")
    end = test.period.end if test.period else None
    st = next((s for s in report.statements if test.name.startswith(NAMES[s.kind])), None)
    if check == 3 or test.printed.fact.concept in NET_INCOME:
        income = next((s for s in report.statements if s.kind == "income"), None)
        column = _column(income, end)
        found = [f for c in NET_INCOME for f in [income.find(c, column)] if f] if income and column is not None else []
        if found and found[0].value:
            return gap / abs(found[0].value), "net income"
    kinds = ["balance", "income"] if check in (1, 4) or (st and st.kind == "balance") else ["income", "balance"]
    for kind in kinds:
        column = _column(next((s for s in report.statements if s.kind == kind), None), end)
        size, name = base(report, kind, column) if column is not None else (None, "")
        if size:
            return gap / size, name
    return None, ""


def _column(st, end) -> int | None:
    return next((i for i, c in enumerate(st.columns) if c.end == end), None) if st else None


def tagging(test: Test) -> list[str]:
    """Signs that the flag may come from how the company tagged its numbers, not from the numbers themselves."""
    out = []
    if test.difference and any(abs(test.difference) == 2 * abs(p.fact.value) for p in test.parts):
        out.append("the difference is exactly twice one of the numbers, as when a sign is reversed in the company's data")
    if "sign in the company's data is reversed" in test.note:
        out.append("a sign in the company's data is reversed")
    if any(t.fact.decimals is None for t in [test.printed, *test.parts] if t):
        out.append("the company's data doesn't say how a number was rounded")
    return out


def _confidence(check: int, test: Test, known: dict[int, Record]) -> tuple[int, str]:
    past = known.get(check, Record())
    level = 3 if past.share >= Fraction(3, 5) else 2 if past.share >= Fraction(2, 5) else 1
    why = (f"on the tuning filings {past.real} of {past.flags} flags from this check were real, in {past.filings} flagged "
           f"filing{'s' if past.filings > 1 else ''}" if past.flags else "this check raised no flags on the tuning filings, so it has no track record")
    problems = tagging(test)
    return max(1, level - len(problems)), "; ".join([why, *problems])


def _percent(share: Decimal) -> str:
    return f"{share:.0%}" if share >= Decimal("0.1") else f"{share:.1%}" if share >= Decimal("0.001") else "less than 0.1%"


def rank(report: Report, results: list[Result], known: dict[int, Record] | None = None) -> list[Ranked]:
    """Every comparison marked Needs review, most important first. Equal points are ordered by size."""
    known, out = record() if known is None else known, []
    for r in results:
        for test in r.tests:
            if test.label != REVIEW:
                continue
            share, name = measured(report, r.number, test)
            confidence, why = _confidence(r.number, test, known)
            weight = share / BIG[name] if name else Decimal(0)
            size = 0 if not name else 3 if weight >= 1 else 2 if weight >= Decimal("0.2") else 1
            gap = "" if test.difference is None else money(abs(test.difference)) if test.printed.fact.unit == "USD" else f"{abs(test.difference).normalize():,f}"
            about = f"{gap} is {_percent(share)} of {name} ({BIG[name]:.0%} or more counts as large)" if name else "there was nothing to measure it against"
            out.append(Ranked(r.number, test, size, confidence, weight, f"Size: {SIZE[size]}, {about}. Confidence: {LEVEL[confidence]}, {why}."))
    out.sort(key=lambda x: (-x.points, -x.weight, x.check, x.test.name, str(x.test.period)))
    for n, x in enumerate(out, 1):
        x.place = n
    return out
