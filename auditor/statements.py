"""Finds the three main statements in a filing and lays them out as the company did."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from statistics import median

from lxml import html

from . import xbrl
from .edgar import Edgar, EdgarError, Filing
from .xbrl import Context, Fact, Role

NAMES = {"balance": "Balance sheet", "income": "Income statement", "cashflow": "Cash flow statement"}


@dataclass
class Row:
    label: str
    depth: int
    concept: str
    cells: list[Fact | None]  # None = the filing gives no number here
    negate: bool = False  # the company shows this number with its sign flipped
    is_total: bool = False  # the company labels this line as a total
    dims: tuple = ()  # set when this line is one part of a breakdown, e.g. product revenue

    @property
    def is_heading(self) -> bool:
        return not any(self.cells)

    def shown(self, i: int):
        fact = self.cells[i]
        return None if fact is None else (-fact.value if self.negate else fact.value)


@dataclass
class Statement:
    kind: str
    title: str
    columns: list[Context]
    rows: list[Row] = field(default_factory=list)
    sec_view: str | None = None  # the SEC's own rendering of this statement
    role: str = ""

    def find(self, concept: str, column: int, closing: bool = False) -> Fact | None:
        """The number printed on this statement. For balances printed twice, closing picks the later one."""
        cells = [r.cells[column] for r in self.rows if r.concept == concept and not r.dims and r.cells[column]]
        return None if not cells else cells[-1 if closing else 0]

    def label(self, concept: str) -> str:
        return next((r.label for r in self.rows if r.concept == concept), concept.split("_", 1)[-1])


@dataclass
class Report:
    filing: Filing
    cover: dict[str, str]
    statements: list[Statement]
    package: "Package | None" = None
    pages: dict[str, str] = field(default_factory=dict)  # fact id -> address of the page it is printed on

    def link(self, fact: Fact) -> str:
        page = self.pages.get(fact.fact_id, self.filing.doc_url)
        return f"{page}#{fact.fact_id}" if fact.fact_id else page


def pick_roles(roles: dict[str, Role]) -> dict[str, Role]:
    """Identify statements by what they contain, because companies title them differently."""
    found: dict[str, Role] = {}
    for role in roles.values():
        if " - Statement - " not in role.title or "parenthetical" in role.title.lower():
            continue
        has = {line.concept.removeprefix("us-gaap_") for line in role.lines}
        if {"Assets", "LiabilitiesAndStockholdersEquity"} <= has:
            kind = "balance"
        elif any(c.startswith("NetCashProvidedByUsedInOperatingActivities") for c in has):
            kind = "cashflow"
        elif has & {"EarningsPerShareBasic", "EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted",
                    "IncomeTaxExpenseBenefit"}:
            kind = "income"
        else:
            continue
        found.setdefault(kind, role)
    return found


def _is_year(ctx: Context) -> bool:
    return 340 <= ctx.days <= 380


def pick_columns(role: Role, facts, instant: bool) -> list[Context]:
    """Whole-company periods that fill a real share of the statement, newest first."""
    concepts = {line.concept for line in role.lines}
    counts = Counter(ctx for concept, ctx in facts
                     if concept in concepts and not ctx.dims and (ctx.days == 0 if instant else _is_year(ctx)))
    if not counts:
        return []
    if instant:  # a restated quarter can fill as much of the balance sheet as a year end does
        years = {c for _, c in facts if not c.dims and _is_year(c)}
        ends = {c.end for c in years} | {xbrl.opening_context(c).end for c in years} | {max(c.end for c in counts)}
        counts = Counter({c: n for c, n in counts.items() if c.end in ends}) or counts
    floor = max(counts.values()) * 0.4
    return sorted((c for c, n in counts.items() if n >= floor), key=lambda c: c.end, reverse=True)


def _split_axes(role: Role) -> set[str]:
    return {line.concept for line in role.lines if line.concept.endswith("Axis")}


def build(kind: str, role: Role, facts, labels) -> Statement:
    title = role.title.split(" - Statement - ")[-1]
    st = Statement(kind, title, pick_columns(role, facts, instant=kind == "balance"))
    axes, in_role = _split_axes(role), {line.concept for line in role.lines}

    def label(concept, role_uri=xbrl.STANDARD_LABEL):
        text = labels.get((concept, role_uri)) or labels.get((concept, xbrl.STANDARD_LABEL))
        text = text or re.sub(r"(?<=[a-z])(?=[A-Z])", " ", concept.split("_", 1)[-1])
        return re.sub(r"\s*\[(Abstract|Member|Line Items|Domain)\]$", "", text)

    def cell(concept, column, label_role, dims=()):
        if (concept, replace(column, dims=dims)) in facts:
            return xbrl.best_fact(facts[(concept, replace(column, dims=dims))])
        if column.start is None:
            return None
        at_start = "periodStart" in label_role
        ctx = xbrl.opening_context(column) if at_start else Context(None, column.end)
        ctx = replace(ctx, dims=dims)
        return xbrl.best_fact(facts[(concept, ctx)]) if (concept, ctx) in facts else None

    for line in role.lines:
        if re.search(r"(Axis|Domain|Member|Table|LineItems)$", line.concept):
            continue
        negate = "negated" in line.label_role.lower()
        text = label(line.concept, line.label_role)
        cells = [cell(line.concept, c, line.label_role) for c in st.columns]
        # Breakdowns the company shows on the statement itself, e.g. product vs. service revenue.
        splits = {ctx.dims for concept, ctx in facts
                  if concept == line.concept and ctx.dims
                  and all(a in axes and m in in_role for a, m in ctx.dims)}
        split_rows = []
        for dims in sorted(splits):
            part = [cell(line.concept, c, line.label_role, dims) for c in st.columns]
            if any(part):
                name = f"{text}: {', '.join(label(m) for _, m in dims)}"
                split_rows.append(Row(name, line.depth + 1, line.concept, part, negate, dims=dims))
        if any(cells) or split_rows or line.concept.endswith("Abstract"):
            st.rows.append(Row(text, line.depth, line.concept, cells, negate,
                               is_total="total" in line.label_role.lower()))
            st.rows.extend(split_rows)
    # Drop headings with nothing under them, then remove unused indentation.
    kept = [r for i, r in enumerate(st.rows) if not r.is_heading
            or any(not s.is_heading for s in _under(st.rows, i))]
    st.rows = kept[1:] if kept and kept[0].is_heading and kept[0].depth == 0 else kept
    base = min((r.depth for r in st.rows), default=0)
    for r in st.rows:
        r.depth -= base
    return st


def _under(rows: list[Row], i: int):
    for r in rows[i + 1:]:
        if r.depth <= rows[i].depth:
            return
        yield r


def fact_positions(document: bytes) -> dict[str, int]:
    """Where each tagged number sits in the filed document. Empty for older filings without inline tags."""
    return {el.get("id"): n for n, el in enumerate(html.fromstring(document).iter())
            if isinstance(el.tag, str) and el.tag.lower() == "ix:nonfraction" and el.get("id")}


def tagged_documents(summary: bytes, primary: str) -> list[str]:
    """The filed pages that hold tagged numbers. Some companies file their statements as an exhibit."""
    names = [f.get("original") for f in xbrl.parse_xml(summary).iter("File") if f.get("original")]
    return [n for n in dict.fromkeys(names) if n.endswith(".htm")] or [primary]


def use_own_copies(st: Statement, facts, positions: dict[str, int]) -> None:
    """A number such as net income appears on several statements. Use the copy printed on this one."""
    def copies(fact):
        return [f for f in facts[(fact.concept, fact.context)] if f.fact_id in positions]

    shown = [f for r in st.rows for f in r.cells if f]
    unique = [positions[c[0].fact_id] for c in map(copies, shown) if len(c) == 1]
    if not unique:
        return
    middle = median(unique)
    nearest = {f.fact_id: min(copies(f), key=lambda c: abs(positions[c.fact_id] - middle)) for f in shown if copies(f)}
    places = sorted(positions[f.fact_id] for f in nearest.values())
    # The last row's prior-year copy can sit just past the last number found, so reach one gap further.
    reach = max((b - a for a, b in zip(places, places[1:])), default=0)
    first, last = places[0], places[-1] + reach
    used: Counter = Counter()
    for row in st.rows:
        for i, f in enumerate(row.cells):
            if f is None or f.fact_id not in nearest:
                continue
            # Printed twice on this statement (e.g. closing cash is next year's opening): take the copies in turn.
            here = sorted((c for c in copies(f) if first <= positions[c.fact_id] <= last),
                          key=lambda c: positions[c.fact_id])
            if not here:
                continue  # every copy is printed far from this statement, so keep the number as it was read
            key = (f.concept, f.context)
            row.cells[i] = here[min(used[key], len(here) - 1)]
            used[key] += 1


def sec_views(summary: bytes) -> dict[str, str]:
    """Statement role -> the SEC's rendered page (R2.htm, R4.htm, ...)."""
    out = {}
    for rep in xbrl.parse_xml(summary).iter("Report"):
        if rep.findtext("Role") and rep.findtext("HtmlFileName"):
            out[rep.findtext("Role")] = rep.findtext("HtmlFileName")
    return out


@dataclass
class Package:
    """Everything the checks need from one filing."""
    filing: Filing
    facts: dict
    cover: dict[str, str]
    labels: dict
    roles: dict[str, Role]
    calculations: bytes
    documents: dict[str, bytes]
    views: dict[str, str]
    sentences: list | None = None  # filled in by passages.py when first needed


def fetch_package(edgar: Edgar, filing: Filing) -> Package:
    names = edgar.filing_files(filing)

    def pick(suffix):
        return next((n for n in names if n.endswith(suffix)), None)

    schema = pick(".xsd")
    instance = pick("_htm.xml") or next(
        (n for n in names if n.endswith(".xml") and n != "FilingSummary.xml"
         and not re.search(r"_(pre|lab|cal|def|ref)\.xml$", n)), None)
    if not schema or not instance:
        raise EdgarError(f"{filing.ticker}: this filing has no machine-readable (XBRL) data")

    def fetch(name):
        return edgar.get(filing.base_url + name)

    roles = xbrl.parse_roles(fetch(schema))
    # Some filers put the layout, labels and subtotal rules inside the schema file.
    xbrl.parse_presentation(fetch(pick("_pre.xml") or schema), roles)
    labels = xbrl.parse_labels(fetch(pick("_lab.xml") or schema))
    facts, cover = xbrl.parse_instance(fetch(instance))
    views, documents = {}, [filing.primary_doc]
    if "FilingSummary.xml" in names:
        summary = fetch("FilingSummary.xml")
        views, documents = sec_views(summary), tagged_documents(summary, filing.primary_doc)
    return Package(filing, facts, cover, labels, roles, fetch(pick("_cal.xml") or schema),
                   {n: fetch(n) for n in documents if n in names}, views)


def load(edgar: Edgar, filing: Filing) -> Report:
    pack = fetch_package(edgar, filing)
    where = {}
    for name, body in pack.documents.items():
        for fact_id, n in fact_positions(body).items():
            where.setdefault(fact_id, (name, n))
    positions = {}
    for k, (fact_id, _) in enumerate(sorted(where.items(), key=lambda x: (list(pack.documents).index(x[1][0]), x[1][1]))):
        positions[fact_id] = k
    chosen = pick_roles(pack.roles)
    statements = []
    for kind in NAMES:
        if kind not in chosen:
            continue
        st = build(kind, chosen[kind], pack.facts, pack.labels)
        st.role = chosen[kind].uri
        use_own_copies(st, pack.facts, positions)
        page = pack.views.get(chosen[kind].uri)
        st.sec_view = filing.base_url + page if page else None
        statements.append(st)
    return Report(filing, pack.cover, statements, pack, {i: filing.base_url + d for i, (d, _) in where.items()})
