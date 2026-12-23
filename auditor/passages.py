"""Finds exact passages in a filing. A quote is only ever text copied from the filing itself."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import quote

from lxml import html

from .statements import Report

RECLASSIFIED = re.compile(
    r"(?i)\b(reclassif\w+|recast|conform(ed)? (to|with) (the )?current|prior[- ](year|period)s?[^.]{0,80}"
    r"(revised|restated|adjusted|recast))")
BLOCKS = {"p", "div", "td", "li"}


@dataclass(frozen=True)
class Passage:
    text: str
    url: str


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def blocks(document: bytes) -> list[str]:
    out = []
    for el in html.fromstring(document).iter("p", "div", "li"):
        if not any(isinstance(c.tag, str) and c.tag in BLOCKS | {"table"} for c in el.iterdescendants()):
            text = squash(el.text_content())
            if len(text) > 40:
                out.append(text)
    return out


def find(report: Report, pattern: re.Pattern) -> list[Passage]:
    found = []
    for name, body in report.package.documents.items():
        for block in blocks(body):
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block):
                if pattern.search(sentence):
                    start = " ".join(sentence.split()[:8])
                    found.append(Passage(sentence, f"{report.filing.base_url}{name}#:~:text={quote(start, safe='')}"))
    return found
