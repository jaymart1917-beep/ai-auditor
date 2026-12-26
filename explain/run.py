"""Explains every item the checks marked Needs review or Explained. Labels are copied through; nothing here can change them."""
from __future__ import annotations

from typing import Callable

import requests

from auditor.checks import EXPLAINED, REVIEW, Result
from auditor.statements import Report

from .find import Filings
from .suggest import suggest
from .words import Writer

GIVE_UP = 2  # failed calls in a row, after which the model isn't asked again


def explain_report(report: Report, last_year: Report | None, results: list[Result], ask: Callable[[str], str] | None = None,
                   progress: Callable[[int, int], None] | None = None) -> list[dict]:
    """One entry per item, in the checks' own order. The model is asked only about Needs review: an Explained item already has a
    reason that code confirmed."""
    items = [(r.number, t) for r in results for t in r.tests if t.label in (REVIEW, EXPLAINED)]
    filings, out, failed, why = Filings(report, last_year), [], 0, ""
    for done, (number, test) in enumerate(items, 1):
        writer = Writer(report, last_year, number, test, filings.has)
        quotes = [{"text": q.text, "url": q.url} for q in test.evidence if filings.has(q.text)] if test.label == EXPLAINED else []
        entry = {"check": number, "test": test.name, "period": str(test.period.end) if test.period else None, "label": test.shown,
                 "finding": (finding := writer.finding()), "meaning": (meaning := writer.meaning(bool(quotes))), "explanation": f"{finding} {meaning}", "reason": None, "quotes": quotes, "source": "code", "problem": ""}
        if test.label == EXPLAINED:
            entry["reason"] = test.note or None
        elif ask and failed >= GIVE_UP:
            entry["problem"] = f"The AI wasn't asked, because it stopped working: {why}"
        elif ask:
            try:
                found = suggest(writer.brief(), filings.candidates(test), ask, filings.has)
                failed = 0
                entry["problem"] = found.problem
                if found.chosen:
                    entry |= {"reason": found.reason, "source": "ai", "quotes": [{"text": c.text, "url": c.url} for c in found.chosen]}
            except Exception as e:  # the code's explanation stands, and the reader is told why there is no suggestion
                failed, why = failed + 1, "The model didn't answer" if isinstance(e, requests.RequestException) else str(e) or type(e).__name__
                entry["problem"] = f"The AI couldn't run: {why}"
        out.append(entry)
        if progress:
            progress(done, len(items))
    return out
