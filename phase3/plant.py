"""Planted errors: which lines are changed, how, and what counts as caught (PHASE3.md section 3).

A plant changes one printed number in memory. The cached filing is never touched.
"""
from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from auditor.checks import CANT, EQUITY, EXPLAINED, NET_INCOME, REVIEW, TEMPORARY_EQUITY, Auditor, Result, Test
from auditor.statements import Report
from auditor.xbrl import Fact, parse_calculations

SEED = "3d55e74a914b580305f228c110250c037cc06815"
KINDS = ("0.5%", "1%", "5%", "20%", "swapped digits", "wrong sign", "wrong year")
PRIOR = "prior year 5%"
CAUGHT, MISSED, NOTHING = "Caught", "Missed", "Nothing planted"
CASH = re.compile(r"us-gaap_(Cash\w*|RestrictedCash\w*|InterestBearingDepositsInBanks)$")


@dataclass(frozen=True)
class Plant:
    accession: str
    statement: str
    concept: str
    label: str
    fact_id: str
    kind: str
    was: str
    now: str  # empty when the change leaves the number as it was
    covered_by: str  # the checks meant to cover this line, e.g. "1 2"


def rng(*key) -> random.Random:
    return random.Random(hashlib.sha256(":".join([SEED, *map(str, key)]).encode()).hexdigest())


def unit(fact: Fact) -> Decimal:
    """The last printed digit, e.g. 1,000 for a statement in thousands."""
    return Decimal(1) if fact.decimals in (None, "INF") else Decimal(10) ** -int(fact.decimals)


def changed(fact: Fact, kind: str, last_year: Fact | None, r: random.Random) -> Decimal | None:
    """The wrong number, or None if this change would leave it as it was."""
    value, step = fact.value, unit(fact)
    if kind.endswith("%"):
        share = Decimal(re.search(r"[\d.]+", kind.removeprefix("prior year ")).group()) / 100
        new = (value * (1 + r.choice((1, -1)) * share) / step).quantize(Decimal(1), ROUND_HALF_UP) * step
    elif kind == "swapped digits":
        digits = str(int(abs(value) / step))
        places = [i for i in range(len(digits) - 1) if digits[i] != digits[i + 1] and not (i == 0 and digits[1] == "0")]
        if not places:
            return None
        i = r.choice(places)
        new = Decimal(digits[:i] + digits[i + 1] + digits[i] + digits[i + 2:]) * step * (1 if value > 0 else -1)
    elif kind == "wrong sign":
        new = -value
    else:
        new = last_year.value if last_year else value
    return None if new == value else new


def covering(report: Report, last_year: Report | None, st, row, column: int) -> str:
    """The checks meant to cover a line, decided from the unchanged filing and the table in PHASE3.md, not from what a check did."""
    c, found = row.concept, []
    if column:  # a prior-year number
        before = next((s for s in last_year.statements if s.kind == st.kind), None) if last_year else None
        fact = row.cells[column]
        shown = before and any(x and x.concept == c and x.context == fact.context for r in before.rows for x in r.cells)
        return "5" if shown else ""
    if st.kind == "balance" and not row.dims and (
            c in EQUITY or TEMPORARY_EQUITY.search(c)
            or c in ("us-gaap_Assets", "us-gaap_Liabilities", "us-gaap_LiabilitiesAndStockholdersEquity")):
        found.append("1")
    rules = parse_calculations(report.package.calculations).get(st.role, {})
    if c in rules or any(c == part for parts in rules.values() for part, _ in parts):
        found.append("2")
    if st.kind != "balance" and c in NET_INCOME and not row.dims:
        found.append("3")
    if not row.dims and st.kind != "income" and CASH.match(c):
        if st.kind == "balance" or "PeriodIncrease" in c or sum(r.concept == c for r in st.rows) > 1:
            found.append("4")
    return " ".join(found)


def draw(report: Report, last_year: Report | None, lines_each: str) -> list[Plant]:
    """`lines_each`: "filing" for one line per filing (tuning), "statement" for one per statement (held-out)."""
    accession = report.filing.accession

    def lines(st, column):
        return [r for r in st.rows if column < len(r.cells) and r.cells[column] and r.cells[column].unit == "USD" and r.cells[column].fact_id]

    r = rng(accession, "lines")
    picks = [(st, r.choice(found)) for st in report.statements if (found := lines(st, 0))]
    if lines_each == "filing":
        picks = [r.choice(picks)] if picks else []
    out = []
    for st, row in picks:
        fact = row.cells[0]
        before = row.cells[1] if len(row.cells) > 1 else None
        for kind in KINDS:
            new = changed(fact, kind, before, rng(accession, st.kind, fact.fact_id, kind))
            out.append(Plant(accession, st.kind, row.concept, row.label, fact.fact_id, kind, str(fact.value),
                             "" if new is None else str(new), covering(report, last_year, st, row, 0)))
    r = rng(accession, "prior year")
    older = [(st, row) for st in report.statements for row in lines(st, 1)]
    if older:
        st, row = r.choice(older)
        fact = row.cells[1]
        new = changed(fact, PRIOR, None, r)
        out.append(Plant(accession, st.kind, row.concept, row.label, fact.fact_id, PRIOR, str(fact.value),
                         "" if new is None else str(new), covering(report, last_year, st, row, 1)))
    return out


class planted:
    """`with planted(report, plant):` changes that one tagged number everywhere the filing uses that same tag, then puts it back."""

    def __init__(self, report: Report, plant: Plant):
        self.report, self.plant = report, plant

    def __enter__(self):
        def swap(f):
            return replace(f, value=Decimal(self.plant.now)) if f and f.fact_id == self.plant.fact_id else f
        self.cells = [(r, r.cells) for st in self.report.statements for r in st.rows]
        facts = self.report.package.facts
        self.facts = {k: v for k, v in facts.items() if any(f.fact_id == self.plant.fact_id for f in v)}
        for row, cells in self.cells:
            row.cells = [swap(f) for f in cells]
        for k, v in self.facts.items():
            facts[k] = [swap(f) for f in v]

    def __exit__(self, *_):
        for row, cells in self.cells:
            row.cells = cells
        self.report.package.facts.update(self.facts)


def _keyed(results: list[Result]) -> dict[tuple, Test]:
    out: dict[tuple, Test] = {}
    for result in results:
        for t in result.tests:
            key, n = (result.number, t.name, t.period), 0
            while (*key, n) in out:
                n += 1
            out[(*key, n)] = t
    return out


def judge(plant: Plant, before: list[Result], after: list[Result]) -> dict:
    """What happened to one planted error, by the definitions fixed in PHASE3.md."""
    old, new = _keyed(before), _keyed(after)

    def was(key):
        return old[key].label if key in old else None

    uses = {k: t for k, t in new.items() if any(x and x.fact.fact_id == plant.fact_id for x in (t.printed, *t.parts))}
    hits = [k for k, t in uses.items() if t.label == REVIEW and was(k) != REVIEW]
    wrong = [t for k, t in uses.items() if t.label == EXPLAINED and was(k) != EXPLAINED]
    if hits:
        result = CAUGHT
    elif all(t.label == CANT for t in uses.values()) and (uses or plant.covered_by):
        result = CANT  # every comparison that uses the line, or none of those meant to cover it, could be made
    else:
        result = MISSED
    elsewhere = any(t.label == REVIEW and was(k) != REVIEW and k not in uses for k, t in new.items())
    return {"result": result, "caught_by": " ".join(sorted({str(k[0]) for k in hits})),
            "wrongly_explained": "" if hits or not wrong else "quote" if any(t.evidence for t in wrong) else "math only",
            "wrong_place": "yes" if elsewhere and not hits else ""}


def test(report: Report, last_year: Report | None, before: list[Result], plant: Plant) -> dict:
    if not plant.now:
        return {"result": NOTHING, "caught_by": "", "wrongly_explained": "", "wrong_place": ""}
    with planted(report, plant):
        return judge(plant, before, Auditor(report, last_year).run())
