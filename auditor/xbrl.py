"""Reads a filing's own XBRL files: the facts, their labels, and how each statement is laid out."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from lxml import etree

XBRLI = "http://www.xbrl.org/2003/instance"
LINK = "http://www.xbrl.org/2003/linkbase"
XLINK = "http://www.w3.org/1999/xlink"
XBRLDI = "http://xbrl.org/2006/xbrldi"
XSI = "http://www.w3.org/2001/XMLSchema-instance"
STANDARD_LABEL = "http://www.xbrl.org/2003/role/label"


def parse_xml(data: bytes):
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
    return etree.fromstring(data, parser)


@dataclass(frozen=True)
class Context:
    start: date | None  # None for a point-in-time balance
    end: date
    dims: tuple[tuple[str, str], ...] = ()  # (axis, member) pairs; empty means the whole company

    @property
    def days(self) -> int:
        return 0 if self.start is None else (self.end - self.start).days + 1


@dataclass(frozen=True)
class Fact:
    concept: str  # e.g. "us-gaap_Assets"
    context: Context
    value: Decimal
    decimals: str | None  # stated precision, used later for rounding tolerance
    unit: str
    fact_id: str | None  # anchor of this number inside the filed document


@dataclass(frozen=True)
class Line:
    concept: str
    label_role: str
    depth: int


@dataclass
class Role:
    uri: str
    title: str
    lines: list[Line] = field(default_factory=list)


def _name(el) -> str:
    prefix = el.prefix or ""
    return f"{prefix}_{etree.QName(el).localname}"


def _context(el) -> Context:
    def when(tag):
        node = el.find(f"{{{XBRLI}}}period/{{{XBRLI}}}{tag}")
        return None if node is None else date.fromisoformat(node.text.strip()[:10])

    dims = [(m.get("dimension").replace(":", "_"), (m.text or "").strip().replace(":", "_"))
            for m in el.iter(f"{{{XBRLDI}}}explicitMember")]
    dims += [(m.get("dimension").replace(":", "_"), "".join(m.itertext()).strip())
             for m in el.iter(f"{{{XBRLDI}}}typedMember")]
    end = when("instant") or when("endDate")
    if end is None:
        raise ValueError("context has no usable period")
    return Context(when("startDate"), end, tuple(sorted(dims)))


def parse_instance(data: bytes) -> tuple[dict[tuple[str, Context], list[Fact]], dict[str, str]]:
    """Return every numeric fact, plus the filing's cover-page text values."""
    root = parse_xml(data)
    contexts, units = {}, {}
    for el in root.iter(f"{{{XBRLI}}}context"):
        try:
            contexts[el.get("id")] = _context(el)
        except ValueError:
            continue
    for el in root.iter(f"{{{XBRLI}}}unit"):
        units[el.get("id")] = "/".join(m.text.strip().split(":")[-1] for m in el.iter(f"{{{XBRLI}}}measure"))
    facts, cover = defaultdict(list), {}
    for el in root:
        ref = el.get("contextRef")
        if ref not in contexts:
            continue
        name, text = _name(el), (el.text or "").strip()
        if el.get("unitRef") is None:
            if name.startswith("dei_") and not contexts[ref].dims:
                cover.setdefault(name[4:], text)
            continue
        if el.get(f"{{{XSI}}}nil") == "true":
            continue  # a dash or blank in the filing: never turned into a zero
        try:
            value = Decimal(text)
        except InvalidOperation:
            continue
        facts[(name, contexts[ref])].append(
            Fact(name, contexts[ref], value, el.get("decimals"), units.get(el.get("unitRef"), ""), el.get("id")))
    return dict(facts), cover


def precision(fact: Fact) -> float:
    return float("inf") if fact.decimals in (None, "INF") else int(fact.decimals)


def best_fact(facts: list[Fact]) -> Fact:
    """The same number can be tagged in several places; prefer the most precise, then the first."""
    return max(facts, key=precision)  # max() keeps the first of equals


def parse_roles(xsd: bytes) -> dict[str, Role]:
    roles = {}
    for el in parse_xml(xsd).iter(f"{{{LINK}}}roleType"):
        roles[el.get("roleURI")] = Role(el.get("roleURI"), (el.findtext(f"{{{LINK}}}definition") or "").strip())
    return roles


def _locators(link) -> dict[str, str]:
    return {loc.get(f"{{{XLINK}}}label"): loc.get(f"{{{XLINK}}}href").split("#")[-1]
            for loc in link.iter(f"{{{LINK}}}loc")}


def parse_labels(data: bytes) -> dict[tuple[str, str], str]:
    out = {}
    for link in parse_xml(data).iter(f"{{{LINK}}}labelLink"):
        locs = _locators(link)
        texts = defaultdict(list)
        for el in link.iter(f"{{{LINK}}}label"):
            texts[el.get(f"{{{XLINK}}}label")].append(
                (el.get(f"{{{XLINK}}}role") or STANDARD_LABEL, "".join(el.itertext()).strip()))
        for arc in link.iter(f"{{{LINK}}}labelArc"):
            concept = locs.get(arc.get(f"{{{XLINK}}}from"))
            for role, text in texts.get(arc.get(f"{{{XLINK}}}to"), []):
                if concept:
                    out.setdefault((concept, role), text)
    return out


def parse_presentation(data: bytes, roles: dict[str, Role]) -> None:
    """Fill each role's lines in the order the company presents them."""
    for link in parse_xml(data).iter(f"{{{LINK}}}presentationLink"):
        uri = link.get(f"{{{XLINK}}}role")
        role = roles.setdefault(uri, Role(uri, ""))
        locs = _locators(link)
        children, has_parent, parents = defaultdict(list), set(), []
        for arc in link.iter(f"{{{LINK}}}presentationArc"):
            if arc.get("use") == "prohibited":
                continue
            a, b = locs[arc.get(f"{{{XLINK}}}from")], locs[arc.get(f"{{{XLINK}}}to")]
            children[a].append((float(arc.get("order") or 1), b, arc.get("preferredLabel") or STANDARD_LABEL))
            has_parent.add(b)
            if a not in parents:
                parents.append(a)

        def walk(concept, label_role, depth, path):
            role.lines.append(Line(concept, label_role, depth))
            for _, child, child_label in sorted(children.get(concept, []), key=lambda c: c[0]):
                if child not in path:
                    walk(child, child_label, depth + 1, path | {child})

        for top in (p for p in parents if p not in has_parent):
            walk(top, STANDARD_LABEL, 0, {top})


def opening_context(ctx: Context) -> Context:
    """Balance at the start of a period = the closing balance of the day before."""
    return Context(None, ctx.start - timedelta(days=1), ctx.dims)


def parse_calculations(data: bytes) -> dict[str, dict[str, list[tuple[str, Decimal]]]]:
    """The company's own subtotal rules: role -> subtotal -> its parts, each with a +1 or -1 weight."""
    out: dict[str, dict[str, list[tuple[str, Decimal]]]] = {}
    for link in parse_xml(data).iter(f"{{{LINK}}}calculationLink"):
        locs = _locators(link)
        rules = out.setdefault(link.get(f"{{{XLINK}}}role"), {})
        for arc in link.iter(f"{{{LINK}}}calculationArc"):
            if arc.get("use") == "prohibited":
                continue
            part = (locs[arc.get(f"{{{XLINK}}}to")], Decimal(arc.get("weight")))
            parts = rules.setdefault(locs[arc.get(f"{{{XLINK}}}from")], [])
            if part not in parts:
                parts.append(part)
    return out
