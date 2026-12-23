"""Downloads this year's and last year's 10-K for the Phase 2 companies. Safe to run again: it only fetches what is missing."""
from __future__ import annotations

import re
import sys
import time
from urllib.parse import urljoin, urlsplit

from . import xbrl
from .edgar import DATA, Edgar, EdgarError, Filing
from .statements import fetch_package

COMPANIES = ["KO", "WMT", "AAPL", "JPM", "PGR", "XOM", "DUK", "PLD", "UNH", "CVR"]
SEC_TAXONOMY = "xbrl.sec.gov"


def taxonomy_seeds(year: int) -> list[str]:
    """SEC reference files the DQC rules open, besides those each filing names itself."""
    parts = ("cyd", "ecd", "exch", "naics", "sic", "stpr", "currency", "country", "dei")
    return [f"https://{SEC_TAXONOMY}/{p}/{year}/{p}-{kind}{year}.xsd" for p in parts for kind in ("", "entire-")]


def reference_years(urls: set[str]) -> set[int]:
    """The rule years the filings themselves use, so a new year is never missed."""
    return {int(y) for u in urls for y in re.findall(r"/(20\d\d)/", u)}


def references(url: str, body: bytes) -> set[str]:
    """SEC taxonomy files that a schema or linkbase points to."""
    found = set()
    for el in xbrl.parse_xml(body).iter():
        for attr in ("schemaLocation", f"{{{xbrl.XLINK}}}href"):
            target = el.get(attr)
            if target and " " not in target:
                full = urljoin(url, target).split("#")[0]
                if urlsplit(full).hostname == SEC_TAXONOMY:
                    found.add(full.replace("http://", "https://"))
    return found


def fetch_taxonomies(edgar: Edgar, queue: set[str], log) -> int:
    seen: set[str] = set()
    ok = 0
    while queue - seen:
        url = min(queue - seen)
        seen.add(url)
        try:
            queue |= references(url, edgar.get(url))
            ok += 1
        except EdgarError as e:
            if "refused" in str(e):
                raise
            log(f"    skipped {url.rsplit('/', 1)[-1]} (not published)")
    return ok


def fetch_filing(edgar: Edgar, filing: Filing) -> set[str]:
    """Fetch one filing and return the SEC taxonomy files it needs."""
    pack = fetch_package(edgar, filing)
    names = edgar.filing_files(filing)
    for name in names:
        if name.endswith("_def.xml") or name == "MetaLinks.json":
            edgar.get(filing.base_url + name)
    for uri, page in pack.views.items():
        if uri in pack.roles and " - Statement - " in pack.roles[uri].title:
            edgar.get(filing.base_url + page)
    schema = next(n for n in names if n.endswith(".xsd"))
    return references(filing.base_url + schema, edgar.get(filing.base_url + schema))


def main() -> int:
    log_file = open(DATA / "download-log.txt", "w", encoding="utf-8")

    def log(text):
        print(text, flush=True)
        print(text, file=log_file, flush=True)

    edgar, failures, taxonomies = Edgar(), [], set()
    started = time.time()
    for n, ticker in enumerate(COMPANIES, 1):
        log(f"[{n}/{len(COMPANIES)}] {ticker}")
        try:
            filings = edgar.annual_reports(ticker, 2)
            if len(filings) < 2:
                failures.append(f"{ticker}: only one 10-K found")
            for filing in filings:
                log(f"    {filing.company}, year ended {filing.period}")
                taxonomies |= fetch_filing(edgar, filing)
            for amended in edgar.filings(ticker, filings[0].cik, "10-K/A", since=filings[-1].filed):
                log(f"    also: 10-K/A filed {amended.filed}")
                edgar.get(amended.doc_url)
        except Exception as e:  # keep going so one problem doesn't cost another full run
            failures.append(f"{ticker}: {type(e).__name__}: {e}")
            log(f"    PROBLEM: {e}")
            if "refused" in str(e):
                break
    log("Shared SEC reference files")
    try:
        for year in reference_years(taxonomies):
            taxonomies |= set(taxonomy_seeds(year))
        log(f"    {fetch_taxonomies(edgar, taxonomies, log)} files")
    except Exception as e:
        failures.append(f"reference files: {e}")
    log("")
    for f in failures:
        log(f"PROBLEM  {f}")
    log(f"FINISHED in {time.time() - started:.0f} seconds with {len(failures)} problems.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
