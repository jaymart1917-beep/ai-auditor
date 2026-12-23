"""Cross-check: compare our statements with the SEC's own rendering of the same filing."""
from __future__ import annotations

import re
from collections import Counter
from decimal import Decimal

from lxml import html

from .statements import Statement

SCALES = {"thousands": 3, "millions": 6, "billions": 9}


def sec_numbers(page: bytes) -> tuple[Counter, int, int]:
    """Every (tag, number) on an SEC page, plus its dollar and share scales."""
    root = html.fromstring(page)
    tables = root.xpath('//table[contains(concat(" ", @class, " "), " report ")]')
    if not tables:
        raise ValueError("no statement table on the SEC page")
    heading = " ".join(tables[0].xpath(".//th//text()")).lower()

    def scale(pattern):
        m = re.search(pattern + r"\s+in\s+(thousands|millions|billions)", heading)
        return SCALES[m.group(1)] if m else 0

    found = Counter()
    for tr in tables[0].xpath(".//tr"):
        tag = re.search(r"defref_([\w.-]+)", " ".join(tr.xpath(".//a/@onclick")))
        if not tag:
            continue
        for td in tr.xpath('./td[contains(@class, "num")]'):
            m = re.search(r"(\()?[^\d(]*(\(?)([\d,]*\.?\d+)", td.text_content())
            if m:
                value = Decimal(m.group(3).replace(",", ""))
                found[(tag.group(1), -value if m.group(1) or m.group(2) else value)] += 1
    return found, scale(r"(?<!/ )\$"), scale("shares")


def compare(st: Statement, page: bytes) -> tuple[int, list[str]]:
    """Return how many numbers match and a description of each that doesn't."""
    sec, usd, shares = sec_numbers(page)
    ours = Counter()
    for row in st.rows:
        for i, fact in enumerate(row.cells):
            if fact:
                exp = {"USD": usd, "shares": shares}.get(fact.unit, 0)
                ours[(row.concept, row.shown(i).scaleb(-exp))] += 1
    problems = [f"only in ours: {c} {v:f} (x{n})" for (c, v), n in (ours - sec).items()]
    problems += [f"only in the SEC's: {c} {v:f} (x{n})" for (c, v), n in (sec - ours).items()]
    return sum((ours & sec).values()), problems
