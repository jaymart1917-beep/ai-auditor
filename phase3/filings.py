"""Downloads the filings Phase 3 needs. It only saves files: no check is run and no number is compared.

Run by download-phase3-filings.cmd. Safe to stop and run again: it fetches only what is missing.
"""
from __future__ import annotations

import csv
import json
import re
import shutil
import sqlite3
import sys
import time

import requests

from auditor.download import fetch_filing, fetch_taxonomies, reference_years, taxonomy_seeds
from auditor.edgar import DATA, Edgar, EdgarError, Filing, load_contact

from .choose import HERE, FilingList, Row, year_before
from .filing_list import GB, KEEP_FREE, ZIP, NotEnoughSpace

NEEDED = 17 * GB  # up to 540 filings at about 20 MB, plus 10 MB of working copies each
MANIFEST = DATA / "phase3" / "filings.json"


def _filing(listing: FilingList, cik: int, name: str, accession: str) -> Filing:
    """The SEC list's own entry for a filing, including the name of its main document."""
    d = json.loads(listing.raw(cik))
    parts = [d["filings"]["recent"], *(json.loads(listing.zip.read(f["name"])) for f in d["filings"]["files"] if f["name"] in listing.names)]
    for p in parts:
        if accession in p["accessionNumber"]:
            i = p["accessionNumber"].index(accession)
            ticker = (d.get("tickers") or [f"CIK{cik}"])[0]
            return Filing(ticker, name, cik, accession, p["form"][i], p["filingDate"][i], p["reportDate"][i], p["primaryDocument"][i])
    raise EdgarError(f"{name}: {accession} isn't in the SEC's list")


def wanted(listing: FilingList) -> list[tuple[str, str, Filing | None]]:
    """(set, role, filing) for every filing the plan needs. A missing prior-year 10-K is kept as None, so it is reported."""
    rows = []
    with open(HERE / "companies.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for role, key in (("10-K", "accession"), ("year before", "prior_accession")):
                rows.append((r["set"], role, _filing(listing, int(r["cik"]), r["company"], r[key])))
    with open(HERE / "corrected.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            cik, part = int(r["cik"]), f"{r['set']}, corrected"
            original = _filing(listing, cik, r["company"], r["accession"])
            rows.append((part, "10-K", original))
            c = listing.company(cik)
            before = year_before(c, Row("10-K", original.accession, original.filed, original.period, [], True))
            rows.append((part, "year before", _filing(listing, cik, r["company"], before.accession) if before else None))
            later = {_filing(listing, cik, r["company"], a) for a in re.findall(r"\d{10}-\d{2}-\d{6}", r["what_changed"])}
            rows.append((part, "correction", correction(later, r["notice_filed"])))
    return rows


def correction(later: set[Filing], notice_filed: str) -> Filing:
    """The first filing with a changed number since the notice, or simply the first if every one came before it."""
    return min(later, key=lambda f: (f.filed < notice_filed, f.filed, f.accession))


def fetch(edgar: Edgar, filing: Filing, pause=time.sleep) -> tuple[set[str], str]:
    """(SEC reference files it needs, problem or ''). A refusal by the SEC, a lost connection or a full disk stops everything."""
    for wait in (10, 30, 0):
        try:
            return fetch_filing(edgar, filing), ""
        except requests.RequestException:
            if not wait:
                raise
            pause(wait)
        except (OSError, sqlite3.Error):
            raise
        except EdgarError as e:
            if "refused" in str(e):
                raise
            return set(), str(e)
        except Exception as e:  # an unusual filing must not stop the rest; it is reported and later counts as Couldn't check
            return set(), f"{type(e).__name__}: {e}"


def run(edgar: Edgar, rows, log, free=lambda: shutil.disk_usage(DATA).free, pause=time.sleep) -> int:
    log(f"Disk space: {free() / GB:.0f} GB free. Needed at most: {NEEDED / GB:.0f} GB.")
    if free() - NEEDED < KEEP_FREE:
        raise NotEnoughSpace(f"Stopped. This would leave less than {KEEP_FREE / GB:.0f} GB free.")
    log(f"{sum(f is not None for *_, f in rows)} filings to get. You can close this window and run it again later; it continues where it stopped.")
    references, manifest, problems, started = set(), [], 0, time.time()
    for n, (part, role, filing) in enumerate(rows, 1):
        if free() < KEEP_FREE:
            raise NotEnoughSpace(f"Stopped: less than {KEEP_FREE / GB:.0f} GB is free.")
        entry = {"set": part, "role": role}
        if filing is None:  # known beforehand, so it isn't a download problem
            entry |= {"company": rows[n - 2][2].company, "problem": "no 10-K for the year before"}
            log(f"    Note: {entry['company']} has no 10-K for the year before")
        else:
            needs, problem = fetch(edgar, filing, pause)
            references |= needs
            entry |= {"cik": filing.cik, "company": filing.company, "form": filing.form, "filed": filing.filed,
                      "period": filing.period, "accession": filing.accession, "problem": problem}
            if problem:
                problems += 1
                log(f"    PROBLEM: {filing.company}, {role}: {problem[:200]}")
        manifest.append(entry)
        if n % 10 == 0 or n == len(rows):
            left = (time.time() - started) / n * (len(rows) - n) / 60
            log(f"[{n}/{len(rows)}] about {left:.0f} minutes left")
    log("Shared SEC reference files")
    for year in reference_years(references):
        references |= set(taxonomy_seeds(year))
    log(f"    {fetch_taxonomies(edgar, references, log)} files")
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    return problems


def main() -> int:
    ZIP.parent.mkdir(parents=True, exist_ok=True)
    with open(ZIP.parent / "filings-log.txt", "w", encoding="utf-8") as file:
        def log(text=""):
            print(text, flush=True)
            print(text, file=file, flush=True)

        started = time.time()
        try:
            problems = run(Edgar(load_contact()), wanted(FilingList(ZIP)), log)
        except (EdgarError, NotEnoughSpace, OSError, sqlite3.Error) as e:
            log(f"\nSTOPPED: {e}\nWhat was downloaded is kept. Run this again to continue.")
            return 1
        log(f"\nFINISHED in {(time.time() - started) / 60:.0f} minutes with {problems} problems. No check was run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
