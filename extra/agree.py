"""Added checks 6 and 7: the same tagged number, period and unit printed again in a note or a sentence should be the same number.

Two copies are compared only if the tag, the period, the unit and the part of the company (segment, discontinued operations and so on)
are all the same, so a number for one segment is never compared with the total. Matching lines by their wording was tried
and dropped: half of the 749 pairs on the tuning set differed, because notes reuse a statement's words for other things."""
from __future__ import annotations

import re
from dataclasses import replace
from decimal import Decimal

from auditor.checks import CANT, REVIEW, Result, Term, Test, compare, overall
from auditor.statements import Report
from auditor.xbrl import STANDARD_LABEL, Fact

from .printed import Printed, printed

POWER = {"thousand": 3, "million": 6, "billion": 9}


def groups(report: Report, pages: dict[str, Printed]) -> list[list[Fact]]:
    """Printed copies of one item: same tag, same period, same part of the company, same unit."""
    out: dict[tuple, list] = {}
    for (concept, context), facts in report.package.facts.items():
        for f in facts:
            if f.fact_id in pages:
                out.setdefault((concept, context, f.unit), []).append(f)
    return list(out.values())


def as_written(fact: Fact, page: Printed) -> Fact:
    """The amount a reader sees. If the sentence says "billion" and the company's tag says millions, the word counts."""
    word = re.match(r"\)?\s*(thousand|million|billion)\b", page.after)
    if not word or POWER[word[1]] == page.scale or fact.unit not in ("USD", "shares"):  # not "2,045 billion cubic feet"
        return fact
    shift = POWER[word[1]] - page.scale
    places = fact.decimals if fact.decimals in (None, "INF") else str(int(fact.decimals) - shift)
    return replace(fact, value=fact.value * Decimal(10) ** shift, decimals=places)


def _against(name: str, fact: Fact, page: Printed, other: Fact, other_page: Printed) -> Test:
    test = compare(name, Term(page.sentence or page.label or name, as_written(fact, page)), [Term(other_page.label or name, other)])
    if test.label == REVIEW and page.digits == other_page.digits and test.printed.fact.value == -other.value:
        test.label, test.note = CANT, "The same digits are printed, but the company's data gives them opposite signs"
    return test


def notes(report: Report, pages: dict[str, Printed] | None = None) -> Result:
    """Check 6: a statement's number against every copy of it in another table, such as a note or the equity statement."""
    pages, tests = printed(report) if pages is None else pages, []
    for facts in groups(report, pages):
        on = next((f for f in facts if pages[f.fact_id].kind == "statement" and pages[f.fact_id].in_table), None)
        for f in facts if on else []:
            page, home = pages[f.fact_id], pages[on.fact_id]
            if page.kind != "statement" and page.in_table:
                tests.append(_against(f"{home.place}: {home.label}", f, page, on, home))
    return overall(6, tests, "No number on the statements is tagged again in a note")


def text(report: Report, pages: dict[str, Printed] | None = None) -> Result:
    """Check 7: a tagged number in a sentence against the same item in a statement or, failing that, another table."""
    pages, tests = printed(report) if pages is None else pages, []
    for facts in groups(report, pages):
        tables = sorted((f for f in facts if pages[f.fact_id].in_table), key=lambda f: pages[f.fact_id].kind != "statement")
        for f in facts:
            page = pages[f.fact_id]
            if not page.sentence:
                continue
            name = f"Text: {report.package.labels.get((f.concept, STANDARD_LABEL), f.concept.split('_', 1)[-1])}"
            if tables:
                tests.append(_against(name, f, page, tables[0], pages[tables[0].fact_id]))
            else:
                tests.append(Test(name, CANT, "No table in the filing shows this item for this period", f.context, Term(page.sentence, f)))
    return overall(7, tests, "No tagged number is printed in a sentence")
