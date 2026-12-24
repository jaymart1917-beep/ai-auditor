"""Where each tagged number is printed: on which statement, in which note, in a table or inside a sentence."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from lxml import html

from auditor.passages import squash
from auditor.statements import NAMES, Report

BLOCKS = {"p", "div", "td", "th", "li", "body"}
SENTENCE_WORDS = 6  # a cell or line with fewer words than this isn't a sentence


@dataclass(frozen=True)
class Printed:
    """One tagged number as a reader sees it."""
    text: str  # the digits on the page
    scale: int  # the power of ten the company's tag applies to those digits
    place: str  # a statement's name, a note's name, or "" when it is neither
    kind: str  # "statement", "note" or "elsewhere"
    in_table: bool
    label: str = ""  # the wording at the start of its table row
    before: str = ""  # for a number in a sentence, the sentence up to the number
    after: str = ""  # and after it

    @property
    def digits(self) -> str:
        return re.sub(r"[^\d.]", "", self.text)

    @property
    def sentence(self) -> str:
        return squash(f"{self.before}{self.text}{self.after}") if self.before or self.after else ""


def _name(tag: str) -> str:
    return tag if isinstance(tag, str) else ""


def _notes(root) -> dict[str, str]:
    """Continued pieces of a note -> the note's tag. Long notes are split into linked pieces."""
    follows = {el.get("continuedat"): el for el in root.iter("ix:nonnumeric", "ix:continuation") if el.get("continuedat")}
    out = {}
    for piece in root.iter("ix:continuation"):
        first, seen = piece, set()
        while _name(first.tag) == "ix:continuation" and first.get("id") in follows and first.get("id") not in seen:
            seen.add(first.get("id"))
            first = follows[first.get("id")]
        if first.get("name"):
            out[piece.get("id")] = first.get("name")
    return out


def _around(block, el) -> tuple[str, str]:
    """The block's text before and after the number."""
    parts, at = [], None

    def walk(node):
        nonlocal at
        if node is el:
            at = len(parts)
        elif isinstance(node.tag, str):
            parts.append(node.text or "")
            for child in node:
                walk(child)
                parts.append(child.tail or "")
    walk(block)
    return "".join(parts[:at]), "".join(parts[at:])


def _cut(before: str, after: str) -> tuple[str, str]:
    """Only the sentence the number is in."""
    starts = [m.end() for m in re.finditer(r"[.!?;]\s+(?=[A-Z(])", before)]
    end = re.search(r"[.!?](\s+(?=[A-Z])|\s*$)", after)
    return before[starts[-1] if starts else 0:], after[:end.start() + 1 if end else len(after)]


def _row_label(row) -> str:
    for cell in row.iter("td", "th"):
        text = squash(cell.text_content())
        if re.search(r"[A-Za-z]{2}", text):
            return text
    return ""


def printed(report: Report) -> dict[str, Printed]:
    """Every tagged number a reader can see, by its id in the filing."""
    on_statement = {f.fact_id: NAMES[st.kind] for st in report.statements for r in st.rows for f in r.cells if f and f.fact_id}
    out: dict[str, Printed] = {}
    for body in report.package.documents.values():
        root = html.fromstring(body)
        notes, tables, found = _notes(root), {}, []
        for el in root.iter("ix:nonfraction"):
            if not el.get("id") or el.get("id") in out:
                continue
            table = row = block = None
            note, hidden = "", False
            for up in el.iterancestors():
                tag = _name(up.tag)
                hidden = hidden or tag in ("ix:header", "ix:hidden")
                table = up if table is None and tag == "table" else table
                row = up if row is None and tag == "tr" else row
                block = up if block is None and tag in BLOCKS else block
                # The outermost text block is the whole note; inner ones are its tables and policies.
                name = up.get("name") if tag == "ix:nonnumeric" else notes.get(up.get("id")) if tag == "ix:continuation" else None
                note = name if name and name.endswith("TextBlock") else note
            if hidden:
                continue
            if table is not None and not note and el.get("id") in on_statement:
                tables.setdefault(table, Counter())[on_statement[el.get("id")]] += 1
            found.append((el, table, row, block, note))
        for el, table, row, block, note in found:
            fact_id, text = el.get("id"), squash(el.text_content())
            before, after = _cut(*_around(block, el)) if block is not None else ("", "")
            words = len(re.findall(r"[A-Za-z]{2,}", before + after))
            sentence = words >= SENTENCE_WORDS and _name(block.tag) != "th"
            if table is not None and sentence and row is not None:  # a wordy row label with its number in the same cell is still a table
                sentence = len([c for c in row.iter("td") if re.search(r"\d", c.text_content())]) == 1 and words >= 2 * SENTENCE_WORDS
            in_table = table is not None and not sentence
            home = tables[table].most_common(1)[0][0] if table in tables else None
            place, kind = (home, "statement") if home else (_title(note), "note") if note else ("", "elsewhere")
            out[fact_id] = Printed(text, int(el.get("scale") or 0), place, kind, in_table, _row_label(row) if in_table and row is not None else "",
                                   before if sentence else "", after if sentence else "")
    return out


def _title(tag: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.sub(r"TextBlock$", "", tag.split(":")[-1]))


def text_blocks(root) -> list[str]:
    """Paragraphs outside the tagged notes, statements and tables, such as management's discussion."""
    for el in list(root.iter("ix:header", "table")):
        el.drop_tree()
    notes = _notes(root)
    inside = {el for el in root.iter("ix:nonnumeric", "ix:continuation") if (el.get("name") or notes.get(el.get("id")) or "").endswith("TextBlock")}
    out = []
    for el in root.iter("p", "div", "li"):
        if any(_name(c.tag) in BLOCKS for c in el.iterdescendants()) or any(up in inside for up in el.iterancestors()):
            continue
        if len(text := squash(el.text_content())) > 40:
            out.append(text)
    return out
