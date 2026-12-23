"""Finds exact passages in a filing. A quote is only ever text copied from the filing itself."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote

from lxml import html

from .statements import Report

# The sentence must be about how earlier figures are presented, not any use of the word "reclassified".
PRIOR = re.compile(r"(?i)\b(prior|previous|previously|comparative)\b")
CHANGED = re.compile(r"(?i)\b(reclassified|recast|restated)\b|\bconform(ed)?\b[^.]{0,30}\b(current|presentation)")
UNRELATED = re.compile(r"(?i)\bsegments?\b|other comprehensive (income|loss)|\bLevel [123]\b")
SALE = re.compile(r"(?i)\breclassified\b[^.]{0,160}\b(to|as) ((non)?current )?(assets )?held for sale\b")
BLOCKS = {"p", "div", "td", "li"}


@dataclass(frozen=True)
class Passage:
    text: str
    url: str


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def blocks(document: bytes) -> list[str]:
    out = []
    root = html.fromstring(document)
    for hidden in root.xpath('//*[local-name()="ix:header" or local-name()="header"]'):
        hidden.drop_tree()  # machine-readable data a reader never sees, so it can't be quoted
    for el in root.iter("p", "div", "li"):
        if not any(isinstance(c.tag, str) and c.tag in BLOCKS | {"table"} for c in el.iterdescendants()):
            text = squash(el.text_content())
            if len(text) > 40:
                out.append(text)
    return out


def sentences(report: Report) -> list[tuple[str, str]]:
    """(document, sentence) pairs, read once per filing because large filings take seconds to parse."""
    if report.package.sentences is None:
        report.package.sentences = list(_sentences(report))
    return report.package.sentences


def _sentences(report: Report):
    seen = set()
    for name, body in report.package.documents.items():
        for block in blocks(body):
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block):
                if sentence not in seen:
                    seen.add(sentence)
                    yield name, sentence


def reasons(report: Report, held_for_sale: bool = False) -> list[Passage]:
    """Sentences that say earlier figures were rearranged, or that something was moved to held for sale."""
    found = []
    for name, sentence in sentences(report):
        moved = PRIOR.search(sentence) and CHANGED.search(sentence) and not UNRELATED.search(sentence)
        if moved or (held_for_sale and SALE.search(sentence)):
            start = " ".join(sentence.split()[:8])
            found.append(Passage(sentence, f"{report.filing.base_url}{name}#:~:text={quote(start, safe='')}"))
    return found


def rank(found: list[Passage], label: str) -> list[Passage]:
    """Sentences naming the changed line first, then general statements about earlier figures, then sales."""
    key = re.sub(r"\W+", " ", label).strip().lower()
    return sorted(found, key=lambda p: (key not in re.sub(r"\W+", " ", p.text).lower(), not PRIOR.search(p.text)))
