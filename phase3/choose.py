"""Picks the Phase 3 companies by the rule in PHASE3.md. Code makes every choice; nothing here is specific to one company."""
from __future__ import annotations

import csv
import hashlib
import json
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from auditor.edgar import Edgar, EdgarError

from .draw import SEED

HERE = Path(__file__).parent
FACTS = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
SIZES = ["Large", "Accelerated", "Small"]  # large accelerated, accelerated, non-accelerated
NEAREST = {"Large": ["Accelerated", "Small"], "Accelerated": ["Small", "Large"], "Small": ["Accelerated", "Large"]}
INDUSTRIES = [  # the first match wins
    ("Health", [(2830, 2836), (3840, 3851), (8000, 8099)]),
    ("Technology", [(3570, 3579), (3660, 3679), (7370, 7379)]),
    ("Energy and mining", [(1000, 1499), (2900, 2999)]),
    ("Construction and real estate", [(1500, 1799), (6500, 6599), (6798, 6798)]),
    ("Food and consumer goods", [(2000, 2399), (2500, 2599), (3100, 3199), (3900, 3999)]),
    ("Industrial", [(2400, 3999)]),
    ("Transport and communications", [(4000, 4899)]),
    ("Utilities", [(4900, 4999)]),
    ("Retail and wholesale", [(5000, 5999)]),
    ("Insurance", [(6300, 6499)]),
    ("Banks and other finance", [(6000, 6999)]),
    ("Other services and farming", [(1, 9999)]),
]
NOT_OPERATING = {6770, 6189}  # blank-check companies, asset-backed issuers
WINDOW = ("2024-01-01", "2024-12-23")
CORRECTIONS_FROM = "2023-07-01"
PER_GROUP, HELD_OUT_PLACES, MAX_CORRECTED = 5, 3, 60
KEY_NUMBERS = {
    "net income": ("NetIncomeLoss", "ProfitLoss"),
    "total assets": ("Assets",),
    "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
    "operating cash flow": ("NetCashProvidedByUsedInOperatingActivities",),
}


@dataclass
class Row:
    form: str
    accession: str
    filed: str
    period: str
    items: list[str]
    inline: bool


@dataclass
class Company:
    cik: int
    name: str
    tickers: list[str]
    sic: int
    sic_name: str
    size: str
    operating: bool
    rows: list[Row] = field(default_factory=list)  # newest first
    incomplete: bool = False  # the SEC's list names an older records file that isn't in the zip

    @property
    def industry(self) -> str:
        return next((name for name, spans in INDUSTRIES if any(a <= self.sic <= b for a, b in spans)), "")

    def tenks(self) -> list[Row]:
        return [r for r in self.rows if r.form == "10-K"]


class FilingList:
    """Reads the SEC's zip without unzipping it."""

    def __init__(self, path: Path):
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())

    def raw(self, cik: int) -> bytes | None:
        name = f"CIK{cik:010d}.json"
        return self.zip.read(name) if name in self.names else None

    def company(self, cik: int, since: str = "2022-06-01") -> Company | None:
        raw = self.raw(cik)
        if raw is None:
            return None
        d = json.loads(raw)
        older = [f["name"] for f in d["filings"]["files"] if f["filingTo"] >= since]
        parts = [d["filings"]["recent"], *(json.loads(self.zip.read(n)) for n in older if n in self.names)]
        rows = [Row(p["form"][i], p["accessionNumber"][i], p["filingDate"][i], p["reportDate"][i],
                    [x.strip() for x in (p["items"][i] or "").split(",")], bool(p["isInlineXBRL"][i]))
                for p in parts for i in range(len(p["form"])) if p["filingDate"][i] >= since]
        text = (d.get("category") or "").lower()
        size = ("Large" if text.startswith("large accelerated") else "Accelerated" if text.startswith("accelerated")
                else "Small" if text.startswith("non-accelerated") else "")
        return Company(cik, d["name"], d.get("tickers") or [], int(d.get("sic") or 0), d.get("sicDescription") or "", size,
                       d.get("entityType") == "operating", sorted(rows, key=lambda r: r.filed, reverse=True),
                       any(n not in self.names for n in older))

    def with_notice(self) -> list[int]:
        """Every filer whose record mentions an 8-K Item 4.02. A quick text search; the real test comes after."""
        return [int(n[3:13]) for n in self.names if n.startswith("CIK") and b"4.02" in self.zip.read(n)]


def days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def not_eligible(c: Company | None) -> str:
    """Why a company can't be used, or '' if it can. PHASE3.md, section 1, rule 4."""
    if c is None:
        return "not in the SEC's list"
    if c.incomplete:
        return "its older filing records are missing from the list"
    if not c.operating or not c.sic or c.sic in NOT_OPERATING:
        return "not an operating company, or no industry code"
    if not c.size:
        return "no size on file"
    tenk = chosen_10k(c)
    if tenk is None:
        return "no 10-K with inline XBRL filed in the 2024 window"
    if year_before(c, tenk) is None:
        return "no 10-K for the year before"
    return ""


def chosen_10k(c: Company) -> Row | None:
    found = [r for r in c.tenks() if WINDOW[0] <= r.filed <= WINDOW[1] and r.inline and r.period]
    return found[-1] if found else None


def year_before(c: Company, tenk: Row) -> Row | None:
    return next((r for r in c.tenks() if r.period and 330 <= days(r.period, tenk.period) <= 400), None)


def notices(c: Company, after: str) -> list[Row]:
    """Item 4.02 notices filed after that day. One filed the same day isn't after it."""
    return [r for r in c.rows if r.form.startswith("8-K") and "4.02" in r.items and r.filed > after]


def rounding(facts: dict) -> dict[str, int]:
    """How each filing rounds its dollars (to 1, thousands, 0.1 million or millions), judged from all its key numbers together.
    The SEC's summaries don't state it, and one number alone, such as exactly 3,000,000, would mislead.
    A dollar is the finest step, so a filing with a number that isn't a whole dollar, such as -21.345, counts as rounded to 1."""
    gaap, values = facts.get("facts", {}).get("us-gaap", {}), {}
    for concept in (c for names in KEY_NUMBERS.values() for c in names):
        for e in gaap.get(concept, {}).get("units", {}).get("USD", []):
            values.setdefault(e["accn"], set()).add(e["val"])
    return {accn: next((u for u in (10 ** 6, 10 ** 5, 10 ** 3) if all(v % u == 0 for v in vals)), 1)
            for accn, vals in values.items()}


def key_changes(facts: dict, original: Row, forms: tuple[str, ...] | None = None) -> tuple[set[str], list[str]]:
    """(key numbers the original filing reports for its own year, descriptions of those a later filing reports differently)."""
    reported, changed, unit = set(), [], rounding(facts)
    gaap = facts.get("facts", {}).get("us-gaap", {})
    for name, concepts in KEY_NUMBERS.items():
        for concept in concepts:
            entries = gaap.get(concept, {}).get("units", {}).get("USD", [])
            own = {}
            for e in entries:
                full_year = "start" not in e or 340 <= days(e["start"], e["end"]) <= 380
                if e["accn"] == original.accession and full_year and abs(days(e["end"], original.period)) <= 7:
                    own[(e.get("start"), e["end"])] = e["val"]
            if own:
                reported.add(name)
            for e in entries:
                was = own.get((e.get("start"), e["end"]))
                if was is None or e["filed"] <= original.filed or (forms and e["form"] not in forms):
                    continue
                if abs(was - e["val"]) > max(unit[original.accession], unit[e["accn"]]) / 2:
                    changed.append(f"{name} {was:,} -> {e['val']:,} in {e['form']} {e['accn']}")
    return reported, list(dict.fromkeys(changed))


def corrected_later(c: Company, facts) -> str:
    """Why this filing can't count as having no known corrections, or ''. PHASE3.md, section 1, rule 5."""
    tenk = chosen_10k(c)
    if notices(c, tenk.filed):
        return "8-K Item 4.02 filed later"
    found = facts(c.cik)
    if found is None:
        return "no number summary to compare"
    reported, changed = key_changes(found, tenk)
    if not {"net income", "total assets"} <= reported:
        return "net income or total assets can't be compared"
    return "a key number was reported differently later" if changed else ""


def fill_groups(candidates, usable) -> tuple[dict, list[str]]:
    """Rules 6 and 7. `candidates` is in draw order. `usable(company)` is asked only when a company is needed."""
    pools: dict[tuple[str, str], list] = {(i, s): [] for i, _ in INDUSTRIES for s in SIZES}
    for c in candidates:
        pools[(c.industry, c.size)].append(c)
    queues = {k: iter(v) for k, v in pools.items()}

    def take(key):
        return next((c for c in queues[key] if usable(c)), None)

    groups = {k: [] for k in pools}
    for key, members in groups.items():
        while len(members) < PER_GROUP and (c := take(key)):
            members.append(c)
    notes = []
    for (industry, size), members in groups.items():
        for other in NEAREST[size]:
            while len(members) < PER_GROUP and (c := take((industry, other))):
                members.append(c)
                notes.append(f"{industry}, {size}: filled with {c.name} (size {other})")
        if len(members) < PER_GROUP:
            notes.append(f"{industry}, {size}: only {len(members)} of {PER_GROUP}. The industry ran out")
    return groups, notes


def split(members: list) -> list[tuple[str, object]]:
    """Rule 8: the first go to tuning, and held-out keeps its places if the group is short."""
    tuning = max(0, len(members) - HELD_OUT_PLACES)
    return [("tuning" if n < tuning else "held-out", c) for n, c in enumerate(members)]


def shuffled(ciks) -> list[int]:
    return sorted(set(ciks), key=lambda cik: hashlib.sha256(f"{SEED}:{cik}".encode()).hexdigest())


def find_corrected(listing: FilingList, ciks: list[int], facts, log) -> list[tuple[Company, Row, Row, list[str]]]:
    """Section 4: (company, original 10-K, notice, what changed), in hash order, at most 60."""
    found, looked = [], 0
    for cik in ciks:
        c = listing.company(cik, CORRECTIONS_FROM)
        if c is None or not c.operating or c.sic in NOT_OPERATING:
            continue
        pairs = [(k, min(later, key=lambda n: n.filed)) for k in c.tenks()
                 if k.inline and k.period and (later := notices(c, k.filed))]
        if not pairs:
            continue
        numbers = facts(cik)
        looked += 1
        if looked % 25 == 0:
            log(f"    looked at {looked} companies with a notice, {len(found)} qualify")
        for tenk, notice in pairs if numbers else []:
            _, changed = key_changes(numbers, tenk, ("10-K", "10-K/A"))
            if changed:
                found.append((c, tenk, notice, changed))
                break
        if len(found) == MAX_CORRECTED:
            break
    log(f"    {looked} companies had a notice after a 10-K filed since {CORRECTIONS_FROM}; {len(found)} qualify")
    return found


def run(edgar: Edgar, path: Path, log) -> None:
    listing = FilingList(path)

    def facts(cik):
        try:
            return edgar.json(FACTS.format(cik))
        except EdgarError as e:
            if "returned 404" in str(e):
                return None
            raise

    with open(HERE / "excluded.csv", encoding="utf-8") as f:
        excluded = {int(r["cik"]) for r in csv.DictReader(f)}
    with open(HERE / "draw_order.csv", encoding="utf-8") as f:
        drawn = [int(r["cik"]) for r in csv.DictReader(f)]

    log("Step 2 of 3: finding real corrected filings")
    corrected = find_corrected(listing, shuffled(set(listing.with_notice()) - excluded), facts, log)
    used = excluded | {c.cik for c, *_ in corrected}

    log("Step 3 of 3: picking companies with no known corrections, in the random order")
    why, candidates = Counter(), []
    for cik in drawn:
        if cik in used:
            why["already used or excluded"] += 1
            continue
        c = listing.company(cik)
        reason = not_eligible(c)
        why[reason or "eligible"] += 1
        if not reason:
            candidates.append(c)
    log(f"    {len(candidates)} of {len(drawn)} companies are eligible")
    screened = Counter()

    def usable(c):
        reason = corrected_later(c, facts)
        screened[reason or "used"] += 1
        if sum(screened.values()) % 25 == 0:
            log(f"    compared {sum(screened.values())} companies' numbers")
        return not reason

    groups, notes = fill_groups(candidates, usable)

    with open(HERE / "companies.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["set", "industry", "size", "filled_group", "cik", "ticker", "company", "sic", "sic_name",
                    "period", "filed", "accession", "prior_accession"])
        for (industry, size), members in groups.items():
            for part, c in split(members):
                k = chosen_10k(c)
                w.writerow([part, industry, c.size, size, c.cik, c.tickers[0] if c.tickers else "", c.name, c.sic, c.sic_name,
                            k.period, k.filed, k.accession, year_before(c, k).accession])
    with open(HERE / "corrected.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["set", "cik", "company", "industry", "size", "period", "filed", "accession", "notice_filed",
                    "notice_accession", "what_changed"])
        for n, (c, k, notice, changed) in enumerate(corrected, 1):
            w.writerow(["tuning" if n % 3 == 0 else "held-out", c.cik, c.name, c.industry, c.size, k.period, k.filed,
                        k.accession, notice.filed, notice.accession, "; ".join(changed)])
    for reason, n in why.most_common():
        log(f"    {n:6,}  {reason}")
    summary = {"drawn": dict(why), "compared": dict(screened), "notes": notes, "corrected": len(corrected),
               "companies": sum(map(len, groups.values()))}
    (HERE / "selection.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"    Picked {summary['companies']} companies and {len(corrected)} corrected filings")
    for note in notes:
        log(f"    {note}")
