"""Added check 8: ordinary sentences outside the notes, which carry no tags, against the statement line they name.

A sentence is compared only if code can read all of it with certainty: it starts with a line's exact wording, then the amount,
then the year. Everything else that looks similar is Couldn't check. A difference is a flag only for lines a sentence can't mean in
another way: the income statement, the balance sheet and net cash totals. Other cash flow lines are adjustments, and text
with the same name often measures something else."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote

from lxml import html

from auditor.checks import CANT, PASS, REVIEW, Result, Term, Test, overall, rounding
from auditor.passages import Passage, squash
from auditor.statements import Report, Statement
from auditor.xbrl import Fact

from .printed import text_blocks

MONTH = "January|February|March|April|May|June|July|August|September|October|November|December"
AMOUNT = r"\(?\$\s?\(?\d[\d,]*(?:\.\d+)?\)?(?:\s(?:thousand|million|billion))?"
AMOUNTS = rf"{AMOUNT}(?:(?:,|,? and)\s{AMOUNT})*"
DATE = rf"(?:(?:{MONTH})\s\d{{1,2}},?\s)?20\d\d\b"
DATES = rf"{DATE}(?:(?:,|,? and)\s{DATE})*"
WHEN = (rf"(?:for|in|during|at|as of)\s(?:each of\s)?(?:the\s)?(?:(?:fiscal|full|calendar)\s)?(?:(?:years?|twelve months)\s)?(?:ended\s)?"
        rf"(?:fiscal\s)?(?P<{{0}}>{DATES})")
LEAD = r"(?P<lead>(?:(?:our|the company[’']s|the|total|consolidated|we reported)\s)*)"
NOUN = r"(?:\s(?:expenses?|costs))?"
MOVED = (r"(?:was|were|totaled|amounted to|of|(?:increased|decreased|grew|declined|rose|fell)\s(?:by\s)?(?:(?:approximately|about)\s)?"
         rf"(?:[^$]{{0,30}}|{AMOUNT},?\s(?:or\s(?:approximately\s)?[\d.]+%,?\s)?)(?:to|from))")
HEDGE = r"\s(?:(?:approximately|about)\s)?"
FIRST = re.compile(rf"(?:,?\s{WHEN.replace('{0}', 'early')},?)?\s{MOVED}{HEDGE}(?P<amounts>{AMOUNTS})(?:,?\s{WHEN.replace('{0}', 'late')})?")
NEXT = re.compile(rf"\b(?:compared (?:to|with)|versus|from|to){HEDGE}(?P<amounts>{AMOUNTS}),?\s{WHEN.replace('{0}', 'late')}")
STARTS = re.compile(rf"(?:,?\s{WHEN.replace('{0}', 'when')},?)?\s{MOVED}{HEDGE}\(?\$")
# Words that can make the amount something other than the whole line for the whole year. An amount that agrees anyway still counts.
NARROWER = re.compile(r"(?i)\b(segments?|quarters?|three|six|nine|adjusted|non-gaap|pro forma|excluding|constant currency|continuing|discontinued"
                      r"|per share|attributable|acquisitions?|related to)\b")
CUT_OFF = "The sentence cuts off the last digits instead of rounding them"
SCALE = {None: 1, "thousand": 10**3, "million": 10**6, "billion": 10**9}
VAGUE = {"total", "other", "balance", "net", "other net", "basic", "diluted", "preferred stock", "common stock"}  # as is any line starting with "other"


def names(label: str) -> set[str]:
    """The ways a line's label can be written in a sentence, e.g. "Net cash provided by (used in) operating activities"."""
    flat = squash(label).lower()
    out = {re.sub(r"\s*\([^)]*\)", "", flat)}
    if swap := re.search(r"\b(\w+ (?:by|in)) \((\w+ (?:by|in))\)", flat):
        out.add(flat.replace(swap[0], swap[2]))
    if re.match(r"net (income|loss|earnings)\b(?! per| attrib)", flat) and len(flat) < 24:
        out |= {"net income", "net loss"}
    return {n.strip(" ,:") for n in out if n.strip(" ,:") not in VAGUE and len(n) > 5 and not n.startswith("other ")}


def lines(report: Report) -> dict[str, list[tuple[Statement, int]]]:
    """Wording -> the statement rows that use it. Wording that fits two rows with different numbers can't be matched."""
    found: dict[str, list] = {}
    for st in report.statements:
        for k, row in enumerate(st.rows):
            if not row.dims and any(c and c.unit == "USD" for c in row.cells):
                for name in names(row.label):
                    found.setdefault(name, []).append((st, k))
    return found


def _columns(report: Report, st: Statement, dates: str) -> list[int | None]:
    """The statement columns a list of dates means. A bare year is the company's own fiscal year, unless a full date came first."""
    out, dated = [], False
    for day, year in re.findall(rf"(?:((?:{MONTH})\s\d{{1,2}}),?\s)?(20\d\d)\b", dates):
        if day:
            try:
                end = datetime.strptime(f"{day} {year}", "%B %d %Y").date()
            except ValueError:  # a date that doesn't exist, such as June 31
                end = None
            fits, dated = [i for i, c in enumerate(st.columns) if c.end == end], True
        elif dated:
            fits = [i for i, c in enumerate(st.columns) if c.end.year == int(year)]
        else:
            focus = report.cover.get("DocumentFiscalYearFocus", "")
            fits = [i for i in range(len(st.columns)) if focus.isdigit() and i == int(focus) - int(year)]
        out.append(fits[0] if len(fits) == 1 else None)
    return out


def printed_amount(text: str) -> tuple[Decimal, Decimal]:
    """The amount in a sentence and the most it can be off by: half of its last printed digit. An amount written out in
    full that ends in 000, such as $3,952,000, was rounded to thousands."""
    m = re.search(r"(\d[\d,]*)(?:\.(\d+))?\)?(?:\s(\w+))?", text)
    scale, places = Decimal(SCALE.get(m[3], 1)), len(m[2] or "")
    if scale == 1 and m[1].endswith(",000") and not places:
        return Decimal(m[1].replace(",", "")), Decimal(500)
    return Decimal(m[1].replace(",", "") + "." + (m[2] or "0")) * scale, Decimal(10) ** -places * scale / 2


def _tests(report: Report, url: str, sentence: str, named) -> list[Test]:
    for name in sorted(named, key=len, reverse=True):
        start = re.match(rf"(?i){LEAD}{re.escape(name)}{NOUN}(?=[\s,])", sentence)
        if start and STARTS.match(sentence, start.end()):
            break
    else:
        return []
    title, source = f"Text: {name}", [Passage(sentence, url)]

    def cant(why):
        return [Test(title, CANT, why, evidence=source)]

    first = FIRST.match(sentence, start.end())
    readings = [(first["amounts"], first["early"] or first["late"])] if first and (first["early"] or first["late"]) else []
    if not readings:
        return cant("The sentence doesn't say which year the amount is for in a way code can read")
    readings += [(m["amounts"], m["late"]) for m in NEXT.finditer(sentence, first.end())]
    adjustment = all(st.kind == "cashflow" and not name.startswith("net cash") for st, _ in named[name])
    narrow = NARROWER.search(sentence) or "total" in start["lead"].lower() or adjustment
    out = []
    for amounts, dates in readings:
        amounts = re.findall(AMOUNT, amounts)
        if len(amounts) != len(re.findall(DATE, dates)):
            out += cant("The sentence lists a different number of amounts and years")
            continue
        for n, amount in enumerate(amounts):
            places = [(st, k, i) for st, k in named[name] for i in [_columns(report, st, dates)[n]] if i is not None and st.rows[k].cells[i]]
            test = _compare(title, sentence, source, amount, [(st.rows[k], st.rows[k].cells[i]) for st, k, i in places], narrow)
            if test.label == REVIEW and (more := next((m for st, k, i in places for m in [_line_and_another(st, k, i, amount)] if m), None)):
                test.label, test.note = CANT, f"The amount equals this line plus \"{more}\", so the sentence counts more than the line does"
            out.append(test)
    return out


def _line_and_another(st: Statement, k: int, i: int, amount: str) -> str | None:
    """The line printed just above or below that, added to this one, gives the amount in the sentence. Any other line is
    left out, because on a long statement one of them often fits by chance and would hide a real difference."""
    value, slack = printed_amount(amount)
    line = st.rows[k].cells[i]
    printed = [r for r in st.rows if not r.is_heading and not r.dims]
    at = next(n for n, r in enumerate(printed) if r is st.rows[k])
    for row in printed[max(0, at - 1):at] + printed[at + 1:at + 2]:
        other = row.cells[i]
        if other and other.value and other.unit == line.unit and abs(value - abs(line.value + other.value)) <= slack + rounding(line) + rounding(other):
            return row.label
    return None


def _compare(title: str, sentence: str, source: list, amount: str, rows: list, narrow) -> Test:
    """Signs aren't compared: a sentence says "net loss of $5 million" where the statement prints (5)."""
    value, slack = printed_amount(amount)
    rounded = [(row, f) for row, f in rows if abs(value - abs(f.value)) <= slack + rounding(f)]
    fits = rounded or [(row, f) for row, f in rows if 0 < abs(f.value) - value < 2 * slack]  # 31.579 written as 31.5
    if not rows or (not fits and len({abs(f.value) for _, f in rows}) > 1):
        return Test(title, CANT, "Two lines use this wording with different numbers" if rows else "The statement doesn't show that year", evidence=source)
    row, fact = (fits or rows)[0]
    gap = value - abs(fact.value)
    test = Test(title, PASS if fits else REVIEW, "" if not gap else "Within rounding" if rounded else CUT_OFF if fits else "Doesn't match", fact.context,
                Term(sentence, Fact(fact.concept, fact.context, value, None, "USD", None)), [Term(row.label, replace(fact, value=abs(fact.value)))], gap, source)
    if test.label == REVIEW and narrow:
        test.label, test.note = CANT, "The amounts differ, but the sentence may be about part of the line, or more than it"
    return test


def _one_meaning(tests: list[Test]) -> None:
    """If the text gives different amounts for the same wording and year, one may be for a segment, so code can't be certain."""
    said: dict[tuple, set] = {}
    for t in tests:
        if t.printed:
            said.setdefault((t.name, t.period), set()).add(t.printed.fact.value)
    agreed = {(t.name, t.period) for t in tests if t.label == PASS}
    for t in tests:
        if t.label == REVIEW and ((t.name, t.period) in agreed or len(said[t.name, t.period]) > 1):
            t.label, t.note = CANT, "The text gives different amounts under this name for this year, so they may be about different things"


def sentences(report: Report) -> Result:
    """Check 8."""
    named, tests, seen = lines(report), [], set()
    for page, body in report.package.documents.items():
        for block in text_blocks(html.fromstring(body)):
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block):
                if "$" in sentence and sentence not in seen:
                    seen.add(sentence)
                    link = f"{report.filing.base_url}{page}#:~:text={quote(' '.join(sentence.split()[:8]), safe='')}"
                    tests += _tests(report, link, sentence, named)
    _one_meaning(tests)
    return overall(8, tests, "No sentence outside the notes starts with a statement line and its amount")
