"""Builds the sheet for judging every held-out flag by hand (PHASE3.md, "How held-out flags are judged").

    python -m phase3.heldout_judge sheet      after the results' fingerprint is committed
    python -m phase3.heldout_judge combine    after both rounds of labels are committed. Labels that disagree become "can't tell"
    python -m phase3.heldout_judge ten        10 random flags for the project owner to check, without labels
    python -m phase3.heldout_judge publish    one readable page with every flag, its quotes and its labels

The flags of the three versions are merged, and the sheet doesn't say which version raised which. Both numbers are looked up on the filings'
own pages and quoted. Every flag is judged twice, and the second judge never sees the first labels. Labels are typed into separate files, so judging
can't change a result. Those files are never overwritten.
"""
from __future__ import annotations

import csv
import hashlib
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from pathlib import Path
from urllib.parse import quote

from lxml import html

from auditor.passages import sentences, squash
from auditor.statements import NAMES, Report, load
from auditor.xbrl import Context

from .choose import HERE
from .false_alarms import CANT_TELL, OURS, REAL, kind_of
from .heldout_score import CHECKS, MAIN, Run, final_labels, flag_id, flag_list, git, rows_of, same_checks, sealed

SHEET, LABELS, NOTES, PAGE, TEN = (HERE / f"heldout-{n}" for n in ("flags.csv", "flag-labels.csv", "flag-notes.csv", "flags.md", "check-10.md"))
FIRST, SECOND = (HERE / f"heldout-flag-labels-{n}.csv" for n in (1, 2))
COLUMNS = ["id", "company", "check", "type", "line", "period", "printed", "printed_as", "printed_quote", "printed_where", "printed_link",
           "compared_with", "compared_with_is", "compared_as", "compared_quotes", "compared_where", "compared_links", "difference", "both_found",
           "not_found", "this_filing", "year_before"]
ROUND_COLUMNS = ["id", "company", "line", "period", "label", "reason"]
LABEL_COLUMNS = ["id", "company", "line", "period", "label_1", "reason_1", "label_2", "reason_2", "label", "reason", "owner_label", "owner_reason"]
NOT_FOUND = "A number wasn't found on a page"
LAST_YEAR = "last year's filing"
WORDS = re.compile(r"(?i)\b(reclassif\w*|restate\w*|revis(?:ed|ion|ions)|correct(?:ed|ing|ion|ions)|recast\w*|conform\w*|adopt(?:ed|ion)|accounting standards?"
                   r"|discontinued|immaterial|round(?:ed|ing)|material weakness(?:es)?|misstat\w*|errors?)\b")


def _context(el) -> Context | None:
    """The period and the part of the company a number on a page is for."""
    def day(tag):
        return next((date.fromisoformat(x.text_content().strip()[:10]) for x in el.iter(f"xbrli:{tag}")), None)
    end = day("instant") or day("enddate")
    dims = [((m.get("dimension") or "").replace(":", "_"), m.text_content().strip().replace(":", "_")) for m in el.iter("xbrldi:explicitmember")]
    return Context(day("startdate"), end, tuple(sorted(dims))) if end else None


def _row(el) -> str:
    """A table row with a space between its cells, which some pages leave out."""
    return squash(" ".join(cell.text_content() for cell in el if isinstance(cell.tag, str)))


@dataclass(frozen=True)
class Found:
    """A number as a reader sees it."""
    shown: str
    row: str
    where: str
    link: str


class Pages:
    """The visible pages of one filing: every tagged number a reader can see, and every table row and sentence."""

    def __init__(self, report: Report):
        self.report, self.numbers, self.texts = report, {}, []  # number's key -> how it is shown, its row, page and link
        self.facts = {f.fact_id: f for same in report.package.facts.values() for f in same if f.fact_id}
        self.places = defaultdict(list)  # line, period and size -> keys
        pages = {name: html.fromstring(body) for name, body in report.package.documents.items()}
        contexts = {el.get("id"): _context(el) for root in pages.values() for el in root.iter()
                    if isinstance(el.tag, str) and el.tag.lower() == "xbrli:context"}
        for name, root in pages.items():
            url = report.filing.base_url + name
            for hidden in root.xpath('//*[local-name()="ix:header" or local-name()="header"]'):
                hidden.drop_tree()  # a reader never sees these
            for el in root.iter():
                if not isinstance(el.tag, str):
                    continue
                if el.tag.lower() == "ix:nonfraction" and not self._hidden(el):
                    self._number(el, name, url, contexts)
                elif el.tag == "tr" and not self._hidden(el) and (text := _row(el)):
                    first = next((x.get("id") for x in el.iter() if isinstance(x.tag, str) and x.tag.lower() == "ix:nonfraction" and x.get("id")), "")
                    self.texts.append((text, f"{url}#{first}" if first else self._to(url, text)))
        self.texts += [(text, self._to(report.filing.base_url + name, text)) for name, text in sentences(report)]

    def _number(self, el, page: str, url: str, contexts: dict) -> None:
        cell = next((a for a in el.iterancestors("td", "p", "div")), el)
        row = next((a for a in el.iterancestors("tr")), None)
        shown = squash(cell.text_content() if row is not None else el.text_content())
        text, key = _row(row) if row is not None else squash(cell.text_content()), el.get("id")
        link = f"{url}#{key}"
        if key not in self.facts:  # some filings' data has no ids, so the number is matched by its line, period and size
            concept, context = (el.get("name") or "").replace(":", "_"), contexts.get(el.get("contextref"))
            size = Decimal(re.sub(r"[^\d.]", "", el.text_content()).strip(".") or 0).scaleb(int(el.get("scale") or 0))
            fact = next((f for f in self.report.package.facts.get((concept, context), []) if abs(f.value) == size), None)
            if fact is None:
                return
            key, link = f"{page} {len(self.numbers)}", link if key else self._to(url, text)
            self.facts[key] = fact
        fact = self.facts[key]
        self.numbers[key] = shown, text, page, link
        self.places[fact.concept, fact.context, abs(fact.value)].append(key)

    @staticmethod
    def _to(url: str, text: str) -> str:
        return f"{url}#:~:text={quote(' '.join(text.split()[:8]), safe='')}"

    @staticmethod
    def _hidden(el) -> bool:
        return any("display:none" in (a.get("style") or "").replace(" ", "").lower() for a in (el, *el.iterancestors()))

    def concepts(self, label: str) -> set[str]:
        """The company's tags for a line with this name. They only help to find the printed number; they prove nothing."""
        wanted, package = squash(label).lower(), self.report.package
        return ({r.concept for st in self.report.statements for r in st.rows if squash(r.label).lower() == wanted}
                | {c for (c, _), text in package.labels.items() if squash(text).lower() == wanted}
                | {c for c, _ in package.facts if c.split("_", 1)[-1].lower() == wanted})

    def find(self, label: str, value: Decimal, period: str, kind: str = "", concepts: set[str] = frozenset()) -> Found | None:
        """The number on the statement where the check read it, or else the same figure for the same line and date elsewhere in the filing."""
        ends = {date.fromisoformat(period)} if period else set()
        wanted, places = squash(label).lower(), []
        for st in self.report.statements:
            for row in st.rows:
                for fact in row.cells:
                    if fact and abs(fact.value) == abs(value):
                        opening = fact.context.start is None and any(c.start and c.start - timedelta(days=1) == fact.context.end and c.end in ends for c in st.columns)
                        if fact.context.end in ends or opening:
                            places.append((squash(row.label).lower() != wanted and row.concept not in concepts, st.kind != kind, opening, NAMES[st.kind], fact))
        for _, _, _, name, fact in sorted(places, key=lambda p: p[:3]):
            for key in (fact.fact_id, *self.places[fact.concept, fact.context, abs(fact.value)]):
                if key in self.numbers:
                    shown, row, page, link = self.numbers[key]
                    return Found(shown, row, f"{name}, {page}", link)
        concepts, notes = concepts | self.concepts(label), []
        for key, (shown, row, page, link) in self.numbers.items():  # a figure from the notes
            fact = self.facts[key]
            if abs(fact.value) == abs(value) and fact.context.end in ends and (fact.concept in concepts or (wanted and wanted in row.lower())):
                notes.append((bool(fact.context.dims), wanted not in row.lower(), len(notes), Found(shown, row, page, link)))
        return min(notes)[-1] if notes else None


def merged(run: Run) -> list[dict]:
    """Every flag of the three versions once, in an order that says nothing about the versions."""
    found = defaultdict(list)
    for v in CHECKS:
        for f in flag_list(run.checks[v]):
            found[flag_id(f)].append(f)
    one = [max(same, key=lambda f: (len(f["parts"]), str(f["parts"]))) | {"id": i} for i, same in found.items()]
    return sorted(one, key=lambda f: (f["company"], int(f["check"]), f["line"], f["period"], f["id"]))


def line_of(f: dict) -> tuple[str, str]:
    """The statement and the printed name of the line, from the comparison's name, such as "Balance sheet: Total assets"."""
    kind = next((k for k, name in NAMES.items() if f["line"].startswith(name + ": ")), "")
    return kind, f["line"].split(": ", 1)[1].removesuffix(", by part") if kind else f["line"]


def row_for(f: dict, this: Pages, before: Pages | None) -> dict:
    kind, label = line_of(f)
    printed, difference = Decimal(f["printed"]), Decimal(f["difference"])
    first, other, lost, tags = this.find(label, printed, f["period"], kind), [], [], this.concepts(label)
    if first is None:
        lost.append(f"{label}: {f['printed']}")
    for name, value in f["parts"]:
        last_year = int(f["check"]) == 5
        got = (before.find(label, Decimal(value), f["period"], kind, tags) if before else None) if last_year else this.find(name, Decimal(value), f["period"], kind)
        other.append((name, value, got))
        if got is None:
            lost.append(f"{name}: {value}")
    if not f["parts"]:
        lost.append("the number it was compared with")
    seen = [g for _, _, g in other if g]
    what = LAST_YEAR if int(f["check"]) == 5 else other[0][0] if len(other) == 1 else "sum of its lines"
    return {"id": f["id"], "company": f["company"], "check": f["check"], "type": kind_of(f["check"]), "line": f["line"], "period": f["period"],
            "printed": f["printed"], "printed_as": first.shown if first else "", "printed_quote": first.row if first else "",
            "printed_where": first.where if first else "", "printed_link": first.link if first else "",
            "compared_with": str(printed - difference), "compared_with_is": what, "compared_as": "\n".join(g.shown for g in seen),
            "compared_quotes": "\n".join(g.row for g in seen), "compared_where": "\n".join(dict.fromkeys(g.where for g in seen)),
            "compared_links": "\n".join(g.link for g in seen), "difference": f["difference"], "both_found": "no" if lost else "yes", "not_found": "\n".join(lost),
            "this_filing": this.report.filing.doc_url, "year_before": before.report.filing.doc_url if before else ""}


def forms(value: Decimal) -> list[str]:
    """How a number may be printed: in full, in thousands or in millions. Forms under three digits would match almost anything."""
    value, out = abs(value), []
    for size in (1, 1000, 1_000_000):
        x = (value / size).normalize()
        if x == x.to_integral_value() or size == 1:
            out.append(f"{x:,f}")
    out = [x for x in out if len(re.sub(r"\D", "", x)) >= 3]
    if value >= 100_000:
        out += [f"{value / 1_000_000:.{n}f} million" for n in (1, 2)]
    return list(dict.fromkeys(out))


def search(f: dict) -> re.Pattern:
    _, label = line_of(f)
    name = r"\W+".join(map(re.escape, re.findall(r"\w+", label)))
    printed, difference = Decimal(f["printed"]), Decimal(f["difference"])
    numbers = [n for v in (printed, printed - difference, difference) for n in forms(v)]
    parts = [rf"\b{name}\b"] if name else []
    parts += [rf"(?<![\d.,]){re.escape(n)}(?!\d|[.,]\d)" for n in dict.fromkeys(numbers)]
    return re.compile("(?i)" + "|".join(parts))


def notes(company: str, found: list[dict], this: Pages, before: Pages | None) -> list[dict]:
    """Every sentence and table row, in both filings, with one of the words, the line's name, either number or the difference."""
    wanted, out = [(f["id"], search(f)) for f in found], []
    for which, pages in (("this filing", this), (LAST_YEAR, before)):
        seen = set()
        for text, link in pages.texts if pages else []:
            if text in seen:
                continue
            seen.add(text)
            words = sorted({w.lower() for w in WORDS.findall(text)})
            ids = {i: sorted({m.lower() for m in p.findall(text)}) for i, p in wanted if p.search(text)}
            if words or ids:
                out.append({"company": company, "filing": which, "words": ", ".join(words), "flags": " ".join(ids),
                            "matches": "; ".join(sorted({m for ms in ids.values() for m in ms})), "quote": text, "link": link})
    return out


def build(run: Run, load_pages) -> tuple[list[dict], list[dict]]:
    """The sheet's rows and the search hits. `load_pages(accession)` gives this filing's pages and last year's."""
    flags_of, sheet, hits = defaultdict(list), [], []
    for f in merged(run):
        flags_of[f["accession"]].append(f)
    for accession, found in flags_of.items():
        this, before = load_pages(accession)
        sheet += [row_for(f, this, before) for f in found]
        hits += notes(found[0]["company"], found, this, before)
    return sheet, hits


def pages_from(run: Run):
    from .tune import filing

    def load_pages(accession: str):
        c = run.filings[accession]
        prior = c.get("year before", {})
        return (Pages(load(run.edgar, filing(run.edgar, c["10-K"]))),
                Pages(load(run.edgar, filing(run.edgar, prior))) if prior.get("accession") and not prior["problem"] else None)
    return load_pages


def save(path: Path, columns: list[str], rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        out = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def write(sheet: list[dict], hits: list[dict], where: Path = HERE, seed: str = "") -> None:
    """The sheet, the search hits and two empty label files. The second is in another order, so it gives nothing away."""
    for name in (FIRST.name, SECOND.name, LABELS.name):
        if (where / name).exists():
            raise SystemExit(f"REFUSED: {name} already exists. Labels are never overwritten")
    save(where / SHEET.name, COLUMNS, sheet)
    save(where / NOTES.name, ["company", "filing", "words", "flags", "matches", "quote", "link"], hits)
    empty = [{k: r[k] for k in ROUND_COLUMNS[:4]} | ({"label": "", "reason": ""} if r["both_found"] == "yes" else {"label": CANT_TELL, "reason": NOT_FOUND}) for r in sheet]
    save(where / FIRST.name, ROUND_COLUMNS, empty)
    save(where / SECOND.name, ROUND_COLUMNS, sorted(empty, key=lambda r: (shuffled(seed, r["company"]), shuffled(seed, r["id"]))))


def shuffled(seed: str, what: str) -> str:
    return hashlib.sha256(f"{seed}:{what}".encode()).hexdigest()


def combined(sheet: list[dict], first: list[dict], second: list[dict]) -> list[dict]:
    """Both labels side by side. If they disagree, the flag is can't tell, which counts as a false alarm."""
    one, two = ({r["id"]: r for r in rows} for rows in (first, second))
    if not {r["id"] for r in sheet} == set(one) == set(two) or not len(sheet) == len(first) == len(second):
        raise SystemExit("REFUSED: the two label files don't hold exactly the flags on the sheet")
    out = []
    for r in sheet:
        a, b = one[r["id"]], two[r["id"]]
        labels = [x["label"].strip().lower() for x in (a, b)]
        if bad := set(labels) - {REAL, OURS, CANT_TELL}:
            raise SystemExit(f"REFUSED: flag {r['id']} has the label {sorted(bad)[0]!r} in one of the rounds")
        agree = labels[0] == labels[1]
        out.append({k: r[k] for k in LABEL_COLUMNS[:4]} | {"label_1": labels[0], "reason_1": a["reason"], "label_2": labels[1], "reason_2": b["reason"],
                   "label": labels[0] if agree else CANT_TELL, "reason": a["reason"] if agree else "The two judgings disagree", "owner_label": "", "owner_reason": ""})
    return out


def agreement(rows: list[dict]) -> str:
    """How often the two judgings disagreed. Flags that code already marked can't tell weren't judged, so they are left out."""
    judged_ = [r for r in rows if r["reason_1"] != NOT_FOUND]
    apart = [r for r in judged_ if r["label_1"] != r["label_2"]]
    kinds = ", ".join(f"{n} {a} then {b}" for (a, b), n in sorted(Counter((r["label_1"], r["label_2"]) for r in apart).items()))
    share = f" ({len(apart) / len(judged_):.1%})" if judged_ else ""
    return (f"Every flag was judged twice, the second time without seeing the first label. The two disagreed on {len(apart)} of {len(judged_)} flags{share}"
            + (f": {kinds}" if kinds else "") + f". Those count as can't tell. {len(rows) - len(judged_)} more were can't tell from the start, because a number wasn't found on a page.")


def ten(sheet: list[dict], main_flags: set[str], seed: str) -> list[dict]:
    """10 flags drawn by the results' own fingerprint, so nobody can pick them. From the main version, and from the others only if it has fewer."""
    return sorted(sheet, key=lambda r: (r["id"] not in main_flags, shuffled(seed + ":check", r["id"])))[:10]


def committed(*files: Path) -> bool:
    return all(f.exists() and not git("status", "--porcelain", "--", str(f)).stdout.strip() for f in files)


def page(sheet: list[dict], labels: list[dict], final: dict[str, dict], title: str = "Every held-out flag, with its quotes and label") -> str:
    """Every flag with its quotes and links. Text from filings is escaped, because it is never trusted."""
    given = {r["id"]: r for r in labels}

    def safe(text):
        return re.sub(r"([\\`*_\[\]|])", r"\\\1", escape(" ".join(str(text).split()), quote=False))
    out = [f"# {title}", "", f"Labels: {REAL}, {OURS} or {CANT_TELL}. {CANT_TELL.capitalize()} counts as a false alarm.",
           "Not an audit opinion or investment advice."]
    for r in sheet:
        mine, end = given.get(r["id"], {}), final.get(r["id"], {"first": "", "owner": "", "final": ""})
        out += ["", f"## {safe(r['company'])}: {safe(r['line'])}, {r['period']}", "",
                f"- Check {r['check']}, {r['type']} (flag {r['id']})",
                f"- Printed: {safe(r['printed_as'] or 'not found on a page')}" + (f", [{safe(r['printed_where'])}](<{r['printed_link']}>): \"{safe(r['printed_quote'])}\"" if r["printed_link"] else "")]
        quotes = list(zip(r["compared_as"].split("\n"), r["compared_quotes"].split("\n"), r["compared_links"].split("\n"))) if r["compared_links"] else []
        out.append(f"- Compared with {safe(r['compared_with_is'])}: {r['compared_with']}")
        out += [f"  - {safe(a)}: \"{safe(q)}\" ([page](<{link}>))" for a, q, link in quotes]
        out += [f"- Difference: {r['difference']}", *([f"- Not found on a page: {safe(r['not_found'])}"] if r["not_found"] else []),
                f"- **Label: {end['final'] or 'none yet'}.** {safe(mine.get('reason', ''))}"]
        if mine.get("label_1") != mine.get("label_2"):
            out += [f"- First judging: {mine['label_1']}. {safe(mine['reason_1'])}", f"- Second judging: {mine['label_2']}. {safe(mine['reason_2'])}"]
        if end["owner"] and end["owner"] != end["first"]:
            out.append(f"- The first label was {end['first'] or 'empty'}. The project owner changed it to {end['owner']}: {safe(mine['owner_reason'])}")
    return "\n".join(out) + "\n"


def main(words: list[str]) -> int:
    from . import heldout, heldout_files
    from .heldout_score import held_out
    if words not in (["sheet"], ["combine"], ["ten"], ["publish"]):
        raise SystemExit("Use: python -m phase3.heldout_judge sheet | combine | ten | publish")
    fingerprint = HERE / heldout.FINGERPRINT
    whole = sealed(heldout.OUT, fingerprint)
    same_checks()
    heldout.same_since_start()
    if words == ["sheet"]:
        if any(f.exists() for f in (FIRST, SECOND, LABELS)):
            raise SystemExit("REFUSED: labels already exist. They are never overwritten")
        run = held_out(heldout.OUT, heldout.companies("held-out"), heldout_files.HeldOutOnly())
        sheet, hits = build(run, pages_from(run))
        sealed(heldout.OUT, fingerprint)  # building the sheet changed nothing
        write(sheet, hits, seed=whole)
        print(f"{len(sheet)} flags to judge, {sum(r['both_found'] == 'no' for r in sheet)} with a number that isn't on a page, {len(hits)} search hits to read")
    elif words == ["combine"]:
        if LABELS.exists():
            raise SystemExit(f"REFUSED: {LABELS.name} already exists. Labels are never overwritten")
        if not committed(SHEET, FIRST, SECOND):
            raise SystemExit("REFUSED: the sheet and both rounds of labels have to be committed first")
        save(LABELS, LABEL_COLUMNS, combined(rows_of(SHEET), rows_of(FIRST), rows_of(SECOND)))
        print(f"Saved {LABELS.name}. The scores haven't been counted")
    elif words == ["ten"]:
        if not committed(LABELS):
            raise SystemExit("REFUSED: the combined labels have to be committed first, so the owner's check can't change them")
        run = held_out(heldout.OUT, heldout.companies("held-out"))
        picked = ten(rows_of(SHEET), {flag_id(f) for f in flag_list(run.checks[MAIN])}, whole)
        TEN.write_text(page(picked, [], {}, "10 random held-out flags to check yourself"), encoding="utf-8")
        print(f"Saved {TEN.name}")
    else:
        PAGE.write_text(page(rows_of(SHEET), rows_of(LABELS), final_labels(SHEET, LABELS)), encoding="utf-8")
        print(f"Saved {PAGE.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
