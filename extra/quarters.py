"""Added check 9: four quarters the 10-K itself states should add up to the year. A missing quarter is never worked out from the others."""
from __future__ import annotations

from datetime import timedelta

from auditor.checks import CANT, Result, Term, Test, compare, overall
from auditor.statements import Report
from auditor.xbrl import STANDARD_LABEL, Context, best_fact

NONE_STATED = "The 10-K doesn't state all four quarters. Companies rarely do"


def _is_quarter(ctx: Context) -> bool:
    return 80 <= ctx.days <= 100  # 12 to 14 weeks, for companies that count in weeks


def _inside(year: Context, quarters: list[Context]) -> list[Context]:
    """The stated quarters that follow each other from the first day of the year."""
    out, start = [], year.start
    while found := next((q for q in quarters if q.start == start and q.end <= year.end), None):
        out.append(found)
        start = found.end + timedelta(days=1)
    return out


def quarterly(report: Report) -> Result:
    """Check 9. Only whole-company dollar amounts: quarterly earnings per share don't add up to the year's, by design."""
    facts, tests = report.package.facts, []
    years = {c for st in report.statements if st.kind != "balance" for c in st.columns}
    stated: dict[str, list[Context]] = {}
    for (concept, ctx), found in facts.items():
        if not ctx.dims and _is_quarter(ctx) and best_fact(found).unit == "USD":
            stated.setdefault(concept, []).append(ctx)
    for concept, quarters in stated.items():
        label = report.package.labels.get((concept, STANDARD_LABEL), concept.split("_", 1)[-1])
        for year in sorted(years, key=lambda c: c.end, reverse=True):
            if (concept, year) not in facts or not any(year.start <= q.start and q.end <= year.end for q in quarters):
                continue
            row, name = _inside(year, quarters), f"Four quarters: {label}"
            if len(row) != 4 or row[-1].end != year.end:
                n = sum(year.start <= q.start and q.end <= year.end for q in quarters)
                tests.append(Test(name, CANT, f"The 10-K states only {n} of the four quarters" if n < 4 else "The quarters stated don't fit the year", year))
                continue
            parts = [Term(f"Quarter ended {q.end}", best_fact(facts[concept, q])) for q in row]
            tests.append(compare(name, Term(label, best_fact(facts[concept, year])), parts))
    return overall(9, tests, NONE_STATED)
