"""Picks the companies for the fair test of checks-v4 by the rules in FAIRTEST.md. It gets number summaries from the SEC, never a 10-K.

    python -m phase3.fair_list              run by download-fair-list.cmd; safe to run again, it keeps what it already has
    python -m phase3.fair_list rehearse     offline and saves nothing: a company whose summary isn't here yet is assumed to be usable
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
import traceback
import zipfile
from collections import Counter
from datetime import datetime

import requests

from auditor.edgar import DATA, Edgar, EdgarError

from .choose import FACTS, HERE, Company, FilingList, chosen_10k, corrected_later, fill_groups, not_eligible, year_before
from .filing_list import ZIP
from .related import OWNERSHIP, profile

LIST, SUMMARY, LOG = HERE / "fair-companies.csv", HERE / "fair-selection.json", DATA / "phase3" / "fair-list-log.txt"
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+")
USED = ("excluded.csv", "companies.csv", "corrected.csv")


def ciks(name: str) -> list[int]:
    with open(HERE / name, encoding="utf-8") as f:
        return [int(r["cik"]) for r in csv.DictReader(f)]


def tie(a: dict, b: dict) -> str:
    """Rule 4: why two companies count as the same group, or ''."""
    if any(not OWNERSHIP.match(a["filings"][x]) and not a["filings"][x].startswith("SC 13") and not a["filings"][x].startswith("SCHEDULE 13")
           for x in a["filings"].keys() & b["filings"].keys()):
        return "a filing in common"
    if a["ein"] and a["ein"] == b["ein"]:
        return "the same tax number"
    if a["names"] & b["names"]:
        return "the same current or former name"
    return "the same phone and address" if a["phone"] and a["phone"] == b["phone"] and a["streets"] & b["streets"] else ""


class Picker:
    """Says whether a company can be used, and remembers the ones it accepted, because later ones can't be tied to them."""

    def __init__(self, screen, profile_of, known: list[dict]):
        self.screen, self.profile_of, self.known = screen, profile_of, list(known)
        self.reasons, self.tied = Counter(), []

    def usable(self, c: Company) -> bool:
        reason = self.screen(c)
        if not reason:
            mine = self.profile_of(c.cik)
            other, why = next(((k, t) for k in self.known if (t := tie(mine, k))), (None, ""))
            if other:
                reason = "tied to a company already used or picked"
                self.tied.append(f"{c.name} is skipped: {why} with {other['name']}")
            else:
                self.known.append(mine)
        self.reasons[reason or "picked"] += 1
        return not reason


def pick(listing: FilingList, screen, log) -> tuple[dict, dict]:
    """`screen(company)` says why a company can't count as having no known corrections, or ''."""
    used = {cik for name in USED for cik in ciks(name)}
    why, candidates = Counter(), []
    for cik in ciks("draw_order.csv"):
        c = None if cik in used else listing.company(cik)
        reason = "already used or excluded" if cik in used else not_eligible(c)
        why[reason or "eligible"] += 1
        if not reason:
            candidates.append(c)
    log(f"    {len(candidates)} companies that nobody has looked at are eligible")
    studied = [profile(listing, cik) for cik in sorted(used) if listing.raw(cik)]
    picker = Picker(screen, lambda cik: profile(listing, cik), studied)

    def usable(c):
        answer = picker.usable(c)
        if picker.reasons.total() % 25 == 0:
            log(f"    looked at {picker.reasons.total()} companies, {picker.reasons['picked']} picked")
        return answer

    groups, notes = fill_groups(candidates, usable)
    return groups, {"drawn": dict(why), "compared": dict(picker.reasons), "tied": picker.tied, "notes": notes, "companies": sum(map(len, groups.values()))}


def rows(groups: dict) -> list[dict]:
    out = []
    for (industry, size), members in groups.items():
        for c in members:
            k = chosen_10k(c)
            out.append({"set": "fair test", "industry": industry, "size": c.size, "filled_group": size, "cik": c.cik, "ticker": c.tickers[0] if c.tickers else "",
                        "company": c.name, "sic": c.sic, "sic_name": c.sic_name, "period": k.period, "filed": k.filed, "accession": k.accession,
                        "prior_accession": year_before(c, k).accession})
    return out


def summaries(edgar: Edgar):
    def facts(cik: int):
        try:
            return edgar.json(FACTS.format(cik))
        except EdgarError as e:
            if "returned 404" in str(e):
                return None
            raise
    return facts


def rehearsal(listing: FilingList) -> None:
    """Shows that the rules fill the groups. A summary that isn't here yet can't rule a company out, so the real list will differ."""
    facts, missing = summaries(Edgar(offline=True)), []

    def screen(c):
        try:
            return corrected_later(c, facts)
        except EdgarError:
            missing.append(c.cik)
            return ""
    groups, summary = pick(listing, screen, lambda *_: None)
    print(json.dumps({**summary, "sizes": dict(Counter(r["size"] for r in rows(groups))), "summaries still to get, at least": len(missing)}, indent=1, ensure_ascii=False))


def main() -> int:
    if sys.argv[1:] == ["rehearse"]:
        rehearsal(FilingList(ZIP))
        return 0
    if LIST.exists():
        print(f"The list is already picked: {LIST}")
        return 0
    with open(LOG, "a", encoding="utf-8") as file:  # added to, never replaced, so an earlier error can still be read
        def log(text=""):
            text = EMAIL.sub("[email]", text)
            print(text, flush=True)
            print(text, file=file, flush=True)
        started = time.time()
        log(f"\n==== {datetime.now():%Y-%m-%d %H:%M:%S}")
        try:
            log("Picking companies for the fair test. This gets number summaries, about 1 to 4 MB each. No 10-K is downloaded.")
            facts = summaries(Edgar())
            groups, summary = pick(FilingList(ZIP), lambda c: corrected_later(c, facts), log)
        except (EdgarError, requests.RequestException, zipfile.BadZipFile, OSError) as e:
            log(f"\nPROBLEM: {e}\nNothing was picked. You can run this again; it keeps what it already has.")
            return 1
        except Exception:
            log(f"\nPROBLEM: the program has a mistake in it. Nothing was picked. The details are saved in {LOG}\n\n{traceback.format_exc()}")
            return 1
        found = rows(groups)
        SUMMARY.write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
        with open(LIST, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(found[0]))
            w.writeheader()
            w.writerows(found)
        for note in summary["tied"] + summary["notes"]:
            log(f"    {note}")
        log(f"\nFINISHED in {time.time() - started:.0f} seconds. {len(found)} companies picked. No 10-K was downloaded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
