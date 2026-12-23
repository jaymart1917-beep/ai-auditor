"""Looks for tuning companies closely related to held-out ones. Only reports; it never changes a list.

Uses the saved SEC filing list. Signs of a tie: the same filing listed under both companies (parents and subsidiaries often file
together, or one reports owning the other), a shared phone, address or tax number, a former name in common, a distinctive word that
only those two names share, or the same insider or major owner reporting for both (Forms 3, 4, 5 and Schedule 13D).
"""
from __future__ import annotations

import csv
import json
import re
import zipfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product

from .choose import HERE, FilingList
from .filing_list import ZIP

COMMON = {"the", "and", "new", "inc", "corp", "ltd", "llc", "holdings", "group", "company"}
OWNERSHIP = re.compile(r"^([345](/A)?|SC(HEDULE)? 13D(/A)?)$")
ACCESSION = re.compile(rb"\d{10}-\d{2}-\d{6}")


def words(name: str) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9 ]+", " ", name.lower()).split() if len(w) > 2 and w not in COMMON}


def profile(listing: FilingList, cik: int) -> dict:
    d = json.loads(listing.raw(cik))
    parts = [d["filings"]["recent"], *(json.loads(listing.zip.read(f["name"])) for f in d["filings"]["files"] if f["name"] in listing.names)]
    streets = {re.sub(r"\W+", " ", f"{a.get('street1') or ''} {a.get('zipCode') or ''}".lower()).strip()
               for a in d.get("addresses", {}).values() if a and a.get("street1")}
    names = {d["name"], *(f["name"] for f in d.get("formerNames") or [])}
    digits = re.sub(r"\D", "", d.get("phone") or "")
    ein = d.get("ein") or ""
    return {"cik": cik, "name": d["name"], "filings": {a: f for p in parts for a, f in zip(p["accessionNumber"], p["form"])},
            "phone": digits if len(digits.strip("0")) >= 7 else "", "streets": streets, "ein": ein if ein.strip("0") else "",
            "names": {re.sub(r"\W+", " ", n.lower()).strip() for n in names}, "words": set().union(*map(words, names))}


def ties(a: dict, b: dict, usage: Counter = Counter()) -> list[str]:
    """`usage` counts how many of the chosen companies use each word; only a word unique to this pair counts."""
    found = []
    if shared := a["filings"].keys() & b["filings"].keys():
        kinds = Counter(a["filings"][x] for x in shared)
        found.append("same filings: " + ", ".join(f"{n} {form}" for form, n in kinds.most_common(4)))
    for key in ("phone", "ein"):
        if a[key] and a[key] == b[key]:
            found.append(f"same {key}")
    if a["streets"] & b["streets"]:
        found.append("same address: " + "; ".join(a["streets"] & b["streets"]))
    if a["names"] & b["names"]:
        found.append("same current or former name")
    elif shared := {w for w in a["words"] & b["words"] if usage[w] <= 2}:
        found.append("similar name: " + ", ".join(sorted(shared)))
    return found


def _scan(job) -> list[tuple[int, str, list[str]]]:
    path, names, wanted = job
    found = []
    with zipfile.ZipFile(path) as z:
        for name in names:
            if hits := wanted.intersection(ACCESSION.findall(z.read(name))):
                found.append((int(name[3:13]), name, sorted(h.decode() for h in hits)))
    return found


def shared_owners(listing: FilingList, companies: list[dict]) -> dict[int, set[int]]:
    """Who filed an ownership report on more than one chosen company: {filer: indexes of the companies}."""
    about = {a.encode(): n for n, c in enumerate(companies) for a, form in c["filings"].items() if OWNERSHIP.match(form)}
    chosen = {c["cik"] for c in companies}
    names = sorted(n for n in listing.names if n.startswith("CIK") and int(n[3:13]) not in chosen)
    wanted, owners = frozenset(about), {}
    with ProcessPoolExecutor(4) as pool:
        for found in pool.map(_scan, [(ZIP, names[i::4], wanted) for i in range(4)]):
            for cik, _, hits in found:
                owners.setdefault(cik, set()).update(about[h.encode()] for h in hits)
    return {cik: seen for cik, seen in owners.items() if len(seen) > 1}


def main() -> None:
    listing = FilingList(ZIP)
    sets: dict[str, list] = {"tuning": [], "held-out": []}
    for file in ("companies.csv", "corrected.csv"):
        with open(HERE / file, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                sets[r["set"]].append(profile(listing, int(r["cik"])))
    pairs = len(sets["tuning"]) * len(sets["held-out"])
    print(f"{len(sets['tuning'])} tuning x {len(sets['held-out'])} held-out = {pairs:,} pairs")
    everyone = sets["tuning"] + sets["held-out"]
    usage = Counter(w for c in everyone for w in c["words"])
    for a, b in product(sets["tuning"], sets["held-out"]):
        if found := ties(a, b, usage):
            print(f"  {a['name']} (tuning) - {b['name']} (held-out): {' | '.join(found)}")
    print("Same insider or major owner reporting for a tuning and a held-out company:")
    for cik, seen in shared_owners(listing, everyone).items():
        sides = [[everyone[n]["name"] for n in sorted(seen) if (n < len(sets["tuning"])) == first] for first in (True, False)]
        if all(sides):
            print(f"  {json.loads(listing.raw(cik))['name']}: {', '.join(sides[0])} (tuning) - {', '.join(sides[1])} (held-out)")
    print("Within one set, for information:")
    for members in sets.values():
        for n, a in enumerate(members):
            for b in members[n + 1:]:
                found = ties(a, b, usage)
                if any(not t.startswith("similar") for t in found):
                    print(f"  {a['name']} - {b['name']}: {' | '.join(found)}")


if __name__ == "__main__":
    main()
