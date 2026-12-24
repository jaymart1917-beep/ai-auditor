"""Finds the passages that might explain a difference, by the search in PHASE3.md (How held-out flags are judged, rule 5), and
confirms that a quote is really printed in the filing."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import quote

from lxml import html

from auditor.checks import Test, rounding, words
from auditor.passages import CHANGED, EVERY, PRIOR, sentences, squash
from auditor.statements import Report

from .words import place, printed_text

# "Amended and restated" is what contracts and charters are called. It says nothing about the numbers.
NOTE_WORDS = re.compile(r"(?i)(?<!amended and )\b(re-?classif\w*|restate\w*|revis(ed|ions?)|correct(ed|ions?)|recast|conform(ed|s)?|adopt(ed|ion)|"
                        r"accounting standards?|discontinued|immaterial|rounding)\b")
# Standard wording found in nearly every filing. It mentions errors and corrections without being about this filing's numbers.
STANDARD = re.compile(r"(?i)internal controls?|material weakness|forward-looking|critical audit|check mark|by reference|\bmay\b|\bcould\b")
MOVED = re.compile(r"(?i)\bre-?classif|\bconform")
REDONE = re.compile(r"(?i)(?<!amended and )\b(restate|recast|revis|correct|error|adopt|discontinued)")
FRAUD = re.compile(r"(?i)fraud")  # such a sentence beside a flag would read as an accusation, so it is never offered
COMMON = set("and of the in from for to by on net total other or a an".split())
MOST = 10  # passages offered for one item


@dataclass(frozen=True)
class Candidate:
    text: str
    url: str
    filing: str  # which 10-K it is from
    score: int = 0


def nospace(text: str) -> str:
    return "".join(text.split())


def hidden(el) -> bool:
    return "display:none" in re.sub(r"\s", "", el.get("style") or "").lower()


class Filings:
    """This year's and last year's filing, each page read once and only when first needed."""

    def __init__(self, report: Report, last_year: Report | None):
        self.reports = {"this year's 10-K": report} | ({"last year's 10-K": last_year} if last_year else {})
        self._pages: list[str] | None = None
        self._rows: list[Candidate] = []
        self._sentences: list[Candidate] | None = None

    def _read(self) -> None:
        self._pages = []
        for name, report in self.reports.items():
            on_statements = {f.fact_id for st in report.statements for r in st.rows for f in r.cells if f and f.fact_id}
            if not on_statements:  # some companies' numbers have no address on the page, so go by the line's name
                on_statements = {words(r.label) for st in report.statements for r in st.rows}
            for document, body in report.package.documents.items():
                root = html.fromstring(body)
                for el in [e for e in root.iter() if isinstance(e.tag, str) and (e.tag in ("ix:header", "script", "style") or hidden(e))]:
                    if el.getparent() is not None:
                        el.drop_tree()  # a reader never sees it, so it can't be quoted
                self._pages.append(nospace(root.text_content()))
                self._rows += self._table_rows(root, name, report.filing.base_url + document, on_statements)

    @staticmethod
    def _table_rows(root, name: str, page: str, on_statements: set):
        """Rows of the notes' tables. Rows of the three statements are left out: they hold the numbers being questioned."""
        for tr in root.iter("tr"):
            if next(tr.iterdescendants("tr"), None) is not None:
                continue
            ids = [e.get("id") for e in tr.iter() if isinstance(e.tag, str) and e.tag == "ix:nonfraction" and e.get("id")]
            cells = [t for t in (squash(td.text_content()) for td in tr.iter("td", "th")) if t]
            if cells and not on_statements & {*ids, words(cells[0])} and re.search(r"[A-Za-z]{3}", cells[0]) and any(re.search(r"\d", c) for c in cells[1:]):
                at = ids[0] if ids else ":~:text=" + quote(" ".join(cells[0].split()[:8]), safe="")
                yield Candidate(" ".join(cells), f"{page}#{at}", name)

    def has(self, text: str) -> bool:
        """The text is on a page a reader can see, word for word. Only spacing and line breaks may differ."""
        if self._pages is None:
            self._read()
        return bool(text.strip()) and any(nospace(text) in page for page in self._pages)

    def everything(self) -> list[Candidate]:
        if self._sentences is None:
            if self._pages is None:
                self._read()
            seen, self._sentences = set(), []
            listed = [Candidate(text, f"{r.filing.base_url}{page}#:~:text={quote(' '.join(text.split()[:8]), safe='')}", name)
                      for name, r in self.reports.items() for page, text in sentences(r)]
            for c in listed + self._rows:
                if c.text not in seen and not FRAUD.search(c.text):
                    seen.add(c.text)
                    self._sentences.append(c)
        return self._sentences

    def candidates(self, test: Test) -> list[Candidate]:
        """The best passages for one item, most promising first."""
        if not test.printed or not test.parts:
            return []
        numbers, gap, names = self._terms(test)
        years = {str(test.period.end.year)}
        rows = set(map(id, self._rows))
        only_moved = "can't cause" in test.note  # code showed that moving amounts between lines can't be the reason
        found = []
        for c in self.everything():
            note, name = bool(NOTE_WORDS.search(c.text)), max((alike(n, c.text) for n in names), default=0)
            hit, close = bool(numbers and numbers.search(c.text)), bool(gap and gap.search(c.text))
            if id(c) in rows and not (hit or close):
                continue  # a table row without any of the numbers says nothing
            if only_moved and not (hit or close) and MOVED.search(c.text) and not REDONE.search(c.text):
                continue
            earlier = bool(PRIOR.search(c.text) or EVERY.search(c.text)) or any(y in c.text for y in years)
            if hit or close or name > 1 or (note and earlier):
                score = 6 * hit + 5 * close + 2 * name + (3 if note and earlier else note) + 2 * bool(
                    earlier and CHANGED.search(c.text)) - 4 * bool(STANDARD.search(c.text))
                if score > 0:
                    found.append(Candidate(c.text, c.url, c.filing, score))
        return sorted(found, key=lambda c: (-c.score, len(c.text)))[:MOST]

    def _terms(self, test: Test):
        """What to look for: both numbers, the difference, and the line's names."""
        this, last = self.reports["this year's 10-K"], self.reports.get("last year's 10-K")
        numbers, names = set(), set()
        for term in [test.printed, *(test.parts if len(test.parts) == 1 else [])]:
            for report in filter(None, (this, last)):
                if spot := place(report, term.fact):
                    names.add(words(spot[1].label))
                    if shown := printed_text(report, term.fact):
                        numbers.add(re.sub(r"[^\d.,]", "", shown))
            numbers |= forms(term.fact.value, test.printed.fact)
        return pattern(numbers), pattern(forms(test.difference, test.printed.fact)), names


def forms(value: Decimal, like) -> set[str]:
    """The ways an amount may be written: in full, in the statement's thousands or millions, or as 10.9 million."""
    value, unit = abs(value), rounding(like) * 2
    out = {f"{value.normalize():,f}"}
    for size, word in ((1000, ""), (10**6, " million"), (10**9, " billion")):
        if unit >= size and value % size == 0:
            out.add(f"{value / size:,.0f}")
        if word and value >= size:
            out |= {f"{value / size:,.1f}{word}", f"{(value / size).quantize(Decimal('0.01')):,f}{word}"}
    return out


def pattern(numbers: set[str]):
    """Finds any of the numbers as a whole number. Short, round or year-like ones match too much to mean anything."""
    kept = [n for n in numbers if len(re.sub(r"\D", "", n).strip("0")) >= (2 if "illion" in n else 3) and not re.fullmatch(r"(19|20)\d\d", n)]
    return re.compile(r"(?<![\d.,])(" + "|".join(map(re.escape, sorted(kept, key=len, reverse=True))) + r")(?![\d]|[.,]\d)") if kept else None


def alike(name: str, text: str) -> int:
    """2 if the line's full name is in the text, 1 if most of its main words are."""
    text = f" {words(text)} "
    main = [w for w in name.split() if w not in COMMON]
    if len(main) > 1 and f" {name} " in text:
        return 2
    return int(len(main) > 1 and sum(f" {w} " in text for w in main) >= 0.75 * len(main)) or int(len(main) == 1 and f" {name} " in text)
