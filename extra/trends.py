"""Added check 10: large changes from year to year. A change is never an inconsistency or an error, so it is only "worth a look"."""
from __future__ import annotations

from decimal import Decimal

from auditor.checks import CANT, Result, Term, Test
from auditor.statements import NAMES, Report, Statement

LOOK, USUAL = "Worth a look", "Nothing unusual"
MOVE, SHARE = Decimal("0.5"), Decimal("0.05")
RULE = ("A line is worth a look if it changed by at least half from last year to this year, and by at least 5% of total assets "
        "(balance sheet) or of revenue (income statement and net cash totals; total assets if no revenue is reported)")
REVENUE = ("us-gaap_Revenues", "us-gaap_RevenueFromContractWithCustomerExcludingAssessedTax", "us-gaap_SalesRevenueNet",
           "us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax", "us-gaap_RevenuesNetOfInterestExpense")


def total(report: Report, concepts: tuple[str, ...], kind: str, column: int) -> Decimal | None:
    """A whole-company total as printed on a statement, or None if it isn't there or isn't above zero."""
    st = next((s for s in report.statements if s.kind == kind), None)
    if st is None or column >= len(st.columns):
        return None
    fact = next((f for c in concepts for f in [st.find(c, column)] if f), None)
    return fact.value if fact and fact.value > 0 else None


def base(report: Report, kind: str, column: int) -> tuple[Decimal | None, str]:
    """What a change is measured against, and its name."""
    if kind == "balance":
        return total(report, ("us-gaap_Assets",), "balance", column), "total assets"
    revenue = total(report, REVENUE, "income", column)
    return (revenue, "revenue") if revenue else (total(report, ("us-gaap_Assets",), "balance", column), "total assets")


def _lines(st: Statement):
    seen = set()
    for row in st.rows:
        if row.dims or row.concept in seen or not any(c and c.unit == "USD" for c in row.cells):
            continue
        if st.kind != "cashflow" or "NetCashProvidedByUsedIn" in row.concept:
            seen.add(row.concept)
            yield row


def trends(report: Report) -> Result:
    """Check 10. Only this year against last year, both as this filing shows them. Earlier changes were last year's news."""
    looks, tests = [], []
    for st in report.statements:
        if len(st.columns) < 2 or not 350 <= (st.columns[0].end - st.columns[1].end).days <= 380:
            tests.append(Test(NAMES[st.kind], CANT, "The filing doesn't show two years in a row", st.columns[0] if st.columns else None))
            continue
        size, against = base(report, st.kind, 0)
        for row in _lines(st):
            new, old = row.cells[:2]
            name = f"{NAMES[st.kind]}: {row.label}"
            if not new or not old or size is None:
                missing = "One of the two years has no number" if not new or not old else "No revenue or total assets to measure the change against"
                tests.append(Test(name, CANT, missing, st.columns[0]))
                continue
            change = new.value - old.value
            look = change and abs(change) >= MOVE * abs(old.value) and abs(change) >= SHARE * size
            note = f"{_times(new.value, old.value)}, a change of {abs(change) / size:.0%} of {against}" if look else ""
            test = Test(name, LOOK if look else USUAL, note, new.context, Term(row.label, new), [Term(row.label, old)], change)
            looks.append((abs(change) / size, test)) if look else tests.append(test)
    looks = [t for _, t in sorted(looks, key=lambda x: -x[0])]  # the largest first
    cant = sum(t.label == CANT for t in tests)
    done = len(looks) + len(tests) - cant
    if not done:
        return Result(10, CANT, tests[0].note if tests else "No statements were found", tests)
    summary = f"{len(looks)} of {done} changes are worth a look; {cant} couldn't be checked. {RULE}"
    return Result(10, LOOK if looks else USUAL, summary, looks + tests)


def _times(new: Decimal, old: Decimal) -> str:
    if not old:
        return "Was zero the year before"
    if (new < 0) != (old < 0) and new:
        return "Changed from negative to positive" if new > 0 else "Changed from positive to negative"
    return f"{abs(abs(new) / abs(old) - 1):.0%} {'larger' if abs(new) > abs(old) else 'smaller'} than the year before"
