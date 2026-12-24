"""Runs the added checks on one filing. They are drafts, shown apart from the five frozen checks."""
from __future__ import annotations

from auditor.checks import Result
from auditor.statements import Report

from . import agree, plain, quarters, trends
from .printed import printed

TITLES = {
    6: "Notes match the statements",
    7: "Tagged numbers in sentences match the tables",
    8: "Other sentences match the statements",
    9: "Four quarters add up to the year",
    10: "Changes worth a look (not inconsistencies)",
}


def added_checks(report: Report) -> list[Result]:
    pages = printed(report)
    return [agree.notes(report, pages), agree.text(report, pages), plain.sentences(report), quarters.quarterly(report), trends.trends(report)]
