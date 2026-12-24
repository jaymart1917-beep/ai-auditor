"""The explanation that code writes for one comparison, for a reader who doesn't know accounting. Every number comes from the filing."""
from __future__ import annotations

import re
from decimal import Decimal
from html import unescape
from typing import Callable

from auditor.checks import EXPLAINED, REVIEW, Term, Test
from auditor.statements import NAMES, Report, Row, Statement
from auditor.xbrl import Context, Fact

MEANING = {
    1: "What a company owns must equal what it owes plus what belongs to its owners. When the two sides differ, a number may be mistyped, left out, "
       "or marked wrongly in the company's data.",
    2: "A total should equal the lines that make it up. When it doesn't, the total or one of its lines may be mistyped or left out, "
       "or a plus or minus sign may be reversed in the company's data.",
    3: "Both statements should show the same profit or loss for the same period. One of the two may be mistyped, or they may measure slightly different things.",
    4: "The cash a company ends the year with should agree everywhere it is printed. A number may be mistyped, or one of them may count cash the other "
       "leaves out, such as money set aside for a special purpose.",
    5: "Companies sometimes change an earlier year's number, for example to move amounts between lines or to fix a mistake. They normally say so in a note.",
}
UNITS = {1000: ", in thousands", 10**6: ", in millions", 10**9: ", in billions"}
UNSURE = "This tool can't tell which number is right."


def printed_text(report: Report, fact: Fact) -> str | None:
    """The number exactly as the filing's page shows it, with any brackets. None if it isn't found on a page."""
    for body in report.package.documents.values() if fact.fact_id else ():
        at = body.find(f'id="{fact.fact_id}"'.encode())
        opened, closed = body.find(b">", at), re.compile(rb"(?i)</ix:nonfraction").search(body, max(at, 0))
        if at < 0 or opened < 0 or not closed:
            continue
        text = unescape(re.sub(rb"<[^>]*>", b"", body[opened + 1:closed.start()]).decode("utf-8", "replace")).strip()
        before = re.sub(rb"<[^>]*>|&nbsp;|&#160;|\s", b"", body[max(0, at - 1500):body.rfind(b"<", 0, at)])
        return f"({text})" if before.endswith((b"(", b"&#40;")) and not text.startswith("(") else text
    return None


def place(report: Report, fact: Fact) -> tuple[Statement, Row] | None:
    """The statement and line a number is printed on."""
    return next(((st, r) for st in report.statements for r in st.rows for f in r.cells
                 if f is fact or (f and f == fact and f.fact_id)), None)


def amount(value: Decimal, unit: str) -> str:
    sign, value = "-" if value < 0 else "", abs(value)
    if unit == "USD/shares":
        places = max(2, -value.normalize().as_tuple().exponent)  # 3.3 is written 3.30, and 0.125 stays as it is
        return f"{sign}${value:,.{places}f} per share"
    text = f"{value.normalize():,f}"
    return f"{sign}${text}" if unit == "USD" else f"{sign}{text} {unit}".strip()


def digits(text: str) -> str:
    return re.sub(r"[^\d.]", "", text)


def day(date) -> str:
    return f"{date:%B} {date.day}, {date.year}"


def span(period: Context) -> str:
    """What the period is called. A new or merged company can report a part of a year."""
    return "date" if period.start is None else "year" if 350 <= (period.end - period.start).days <= 380 else "period"


def when(period: Context) -> str:
    kind = span(period)
    if kind == "period":
        return f"For the period from {day(period.start)} to {day(period.end)}"
    return f"{'As of' if kind == 'date' else 'For the year ended'} {day(period.end)}"


def share(part: Decimal, whole: Decimal, name: str) -> str:
    percent = abs(part / whole) * 100 if whole else 1000
    return "" if percent >= 1000 else f", or less than 0.1% of {name}" if percent < Decimal("0.1") else f", or about {percent:.1f}% of {name}"


def one_digit_apart(a: Decimal, b: Decimal) -> bool:
    a, b = (f"{abs(x).normalize():f}" for x in (a, b))
    return len(a) == len(b) >= 4 and sum(x != y for x, y in zip(a, b)) == 1


class Writer:
    """Words one comparison. Signs follow the page, because a company's data can store a number the other way round."""

    def __init__(self, report: Report, last_year: Report | None, number: int, test: Test, has: Callable[[str], bool]):
        self.report, self.last_year, self.number, self.test, self.has = report, last_year, number, test, has
        self.ties = number != 5 and test.label == EXPLAINED  # code found the numbers that agree, so there is no gap to describe
        self.side = self._side(report, test.printed.fact) if test.printed else 1

    def _side(self, report: Report, fact: Fact) -> int:
        shown = printed_text(report, fact)
        return -1 if shown and fact.value and shown.startswith(("(", "-", "−")) != (fact.value < 0) else 1

    def number_of(self, report: Report, fact: Fact, value: Decimal) -> str:
        """The amount in full, and as printed when that looks different, so the reader can find it on the page."""
        full, shown = amount(value, fact.unit), printed_text(report, fact)
        if shown is None or (digits(shown) == digits(full) and ("(" in shown) == (value < 0)):
            return full
        times = abs(value) / Decimal(digits(shown)) if re.fullmatch(r"\d+(\.\d+)?", digits(shown)) and Decimal(digits(shown)) else 1
        return f"{full} (printed as “{shown}”{UNITS.get(times, '')})"

    def line(self, report: Report, term: Term) -> tuple[str, str]:
        """Where a number is printed, and what the line is called there."""
        found = place(report, term.fact)
        return (f"the {NAMES[found[0].kind].lower()}", found[1].label) if found else ("its notes", term.label)

    def name(self, label: str) -> str:
        """Quote marks mean the words are on the page. Some names exist only in the company's data, so those get none."""
        if self.has(label):
            return f"“{label}”"
        spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
        return f"the line {spaced.lower() if spaced != label and ' ' not in label else label}"

    def compared(self) -> str:
        """The other side of the comparison: one printed number, or the sum of several."""
        t, side = self.test, self.side
        if self.number == 5:
            was = t.parts[0]
            there, label = self.line(self.last_year, was)
            here = self.line(self.report, t.printed)[1]
            called = f" (called {self.name(label)} there)" if place(self.last_year, was.fact) and label != here and self.has(label) else ""
            if same := self.same_digits():
                return (f"Last year's 10-K, in {there}, prints the same digits for the same {span(t.period)}, “{same}”. But the data filed with it "
                        f"records them as only {amount(side * was.weight * was.fact.value, was.fact.unit)}.")
            return (f"Last year's 10-K, in {there}, gives the same line{called} for the same {span(t.period)} as "
                    f"{self.number_of(self.last_year, was.fact, side * was.weight * was.fact.value)}.")
        if len(t.parts) == 1 and t.parts[0].weight == 1:
            where, label = self.line(self.report, t.parts[0])
            fact = t.parts[0].fact
            return f"But {'a note' if where == 'its notes' else where} prints {self.name(label)} as {self.number_of(self.report, fact, self._side(self.report, fact) * fact.value)}."
        total = amount(side * (t.printed.fact.value - t.difference), t.printed.fact.unit)
        but = "The" if self.ties else "But the"
        if len(t.parts) <= 3:
            each = [f"{self.name(self.line(self.report, p)[1])} ({amount(side * p.weight * p.fact.value, p.fact.unit)})" for p in t.parts]
            return f"{but} numbers that should make it up come to {total}: {' and '.join([', '.join(each[:-1]), each[-1]] if each[1:] else each)}."
        return f"{but} {len(t.parts)} lines that should make it up add to {total}."

    def same_digits(self) -> str | None:
        """The digits, if both pages print the same ones and only last year's data left out the thousands or millions."""
        now, was = self.test.printed.fact, self.test.parts[0].fact
        if self.number != 5 or not was.value or abs(now.value / was.value) not in (1000, 10**6):
            return None
        here, there = printed_text(self.report, now), printed_text(self.last_year, was)
        return there if here and there and digits(here) == digits(there) else None

    def clue(self) -> str:
        """A pattern in the numbers that often has a simple cause. It is a hint, never a conclusion."""
        t = self.test
        if t.label != REVIEW or not t.difference:
            return ""
        if len(t.parts) > 1:
            for times, why in ((2, "twice the amount of"), (1, "the amount of")):
                hit = [p for p in t.parts if p.fact.value and abs(p.fact.value) * times == abs(t.difference)]
                if len(hit) == 1:
                    cause = "a plus or minus sign is reversed" if times == 2 else "a line is left out or counted twice"
                    return f"The gap is exactly {why} {self.name(self.line(self.report, hit[0])[1])}. That can happen when {cause}."
        elif one_digit_apart(t.printed.fact.value, t.parts[0].fact.value):
            return "The two numbers differ in a single digit, which can happen with a typing mistake."
        return ""

    def finding(self) -> str:
        """Which two numbers disagree, where each is printed, and by how much."""
        t = self.test
        if not t.printed or not t.parts or t.difference is None:
            return f"{t.name}. {t.note}".strip()
        fact, unit = t.printed.fact, t.printed.fact.unit
        where, label = self.line(self.report, t.printed)
        out = [f"{when(t.period)}, {'a note' if where == 'its notes' else where} in this 10-K prints {self.name(label)} as "
               f"{self.number_of(self.report, fact, self.side * fact.value)}.", self.compared()]
        size = (share(t.difference, t.parts[0].fact.value, "last year's figure") if self.number == 5 else
                share(t.difference, fact.value, "the first number"))
        if self.ties:
            out.append("The two match." if not t.difference else "The two match, apart from rounding.")
        elif not self.same_digits():
            out.append(f"The two differ by {amount(abs(t.difference), unit)}{size}.")
        if any("“(" in x for x in out):
            out.append("Brackets around a number mean minus.")
        return " ".join(out)

    def shows(self) -> str:
        """What code worked out about the gap beyond its size."""
        note = self.test.note.removeprefix("Doesn't match").strip(". ")
        return f"What the numbers show: {note}." if note else ""

    def brief(self) -> str:
        """What the model is told about the item."""
        return f"{self.finding()} {self.shows()}".strip()

    def meaning(self, quoted: bool = False) -> str:
        """`quoted` says whether a sentence that was found on the filing's page is shown with this."""
        t = self.test
        if t.label == EXPLAINED:
            proof = ("The filing's own words are quoted below." if quoted else
                     "A sentence that says so was found, but it couldn't be matched to the page word for word, so it isn't shown." if t.evidence else
                     f"The numbers account for the {'change' if self.number == 5 else 'difference'}, but no sentence in the filing was found that says so.")
            return f"Why this counts as explained: {t.note.strip('. ')}. {proof}"
        found = [self.shows(), self.clue(), MEANING[self.number]]
        found.append("No confirmed reason was found here, so it is worth reading the filing." if self.number == 5 else UNSURE)
        return " ".join(x for x in found if x)
