"""A few well-known numbers from the statements, rounded for reading, each linked to the filing. They play no part in the checks."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from auditor.statements import Report
from auditor.xbrl import Fact

# What each number is called, its statement, and the data tags it can have. The first tag found on the statement is used.
FIGURES = (
    ("Sales and other income", "income", ("Revenues", "RevenuesNetOfInterestExpense", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax")),
    ("Profit", "income", ("NetIncomeLoss", "ProfitLoss")),
    ("Cash", "balance", ("CashAndCashEquivalentsAtCarryingValue", "CashAndDueFromBanks", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")),
    ("Everything it owns", "balance", ("Assets",)),
)


@dataclass
class Figure:
    name: str
    line: str  # what the filing calls it
    facts: list[Fact]  # newest first

    @property
    def values(self) -> list[Decimal]:
        return [f.value for f in self.facts]


def figures(report: Report) -> list[Figure]:
    """A number the statement doesn't have is left out, never worked out."""
    out = []
    for name, kind, tags in FIGURES:
        st = next((s for s in report.statements if s.kind == kind), None)
        for tag in tags if st else ():
            facts = [st.find(f"us-gaap_{tag}", i) for i in range(len(st.columns))]
            if facts and facts[0] and facts[0].unit == "USD":
                newest = facts[:facts.index(None)] if None in facts else facts
                out.append(Figure("Loss" if name == "Profit" and newest[0].value < 0 else name, st.label(f"us-gaap_{tag}"), newest))
                break
    return out


def short(value: Decimal) -> str:
    size = abs(value)
    for step, word in ((10**12, "trillion"), (10**9, "billion"), (10**6, "million")):
        if size >= step:
            return f"{'−' if value < 0 else ''}${size / step:,.1f} {word}"
    return f"{'−' if value < 0 else ''}${size:,.0f}"


def change(values: list[Decimal]) -> str:
    """Compared with the year before. A percentage only makes sense when both numbers are above zero."""
    if len(values) < 2:
        return ""
    now, before = values[:2]
    if now <= 0 or before <= 0 or now > 10 * before:
        return f"{short(before)} the year before"
    percent = (now - before) / before * 100
    if abs(percent) < Decimal("0.05"):
        return "About the same as the year before"
    return f"{'Up' if percent > 0 else 'Down'} {abs(percent):,.1f}% from the year before"
