"""SEC EDGAR client: stays under the rate limit, talks only to the SEC, caches everything."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = ROOT / "config.local.json"
ALLOWED_HOSTS = {"www.sec.gov", "data.sec.gov"}
MIN_INTERVAL = 0.2  # 5 requests/second; the SEC's published maximum is 10
DAY = 86400


class EdgarError(RuntimeError):
    pass


def load_contact(path: Path = CONFIG) -> str:
    """The contact the user typed into the gitignored config file."""
    contact = ""
    if path.exists():
        contact = json.loads(path.read_text(encoding="utf-8-sig")).get("contact_email", "").strip()
    if "@" not in contact:
        raise EdgarError(f"Add your contact email to {path.name} first. The SEC asks automated tools for one.")
    return contact


def save_contact(text: str, path: Path = CONFIG) -> bool:
    text = text.strip()
    if "@" not in text or any(c.isspace() for c in text):
        return False
    path.write_text(json.dumps({"contact_email": text}, indent=2) + "\n", encoding="utf-8")
    return True


@dataclass(frozen=True)
class Filing:
    ticker: str
    company: str
    cik: int
    accession: str  # with dashes
    form: str
    filed: str
    period: str
    primary_doc: str

    @property
    def base_url(self) -> str:
        return f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{self.accession.replace('-', '')}/"

    @property
    def doc_url(self) -> str:
        return self.base_url + self.primary_doc

    @property
    def index_url(self) -> str:
        return f"{self.base_url}{self.accession}-index.htm"


class Edgar:
    def __init__(self, contact: str | None = None, data_dir: Path = DATA, session=None, offline: bool = False):
        self._contact = contact
        self.offline = offline
        self.files = data_dir / "cache"
        self.files.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(data_dir / "auditor.sqlite3")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS cache("
            "url TEXT PRIMARY KEY, file TEXT NOT NULL, sha256 TEXT NOT NULL, fetched_at REAL NOT NULL)"
        )
        self.session = session or requests.Session()
        self._last = 0.0

    def get(self, url: str, max_age: float | None = None) -> bytes:
        """Return a URL's bytes. Filed documents never change, so by default the cache never expires."""
        row = self.db.execute("SELECT file, sha256, fetched_at FROM cache WHERE url=?", (url,)).fetchone()
        if row and (self.offline or max_age is None or time.time() - row[2] < max_age):
            path = self.files / row[0]
            if path.exists():
                body = path.read_bytes()
                if hashlib.sha256(body).hexdigest() == row[1]:
                    return body  # a damaged cache file falls through and is downloaded again
        if self.offline:
            raise EdgarError(f"Not in the cache: {url}")
        body = self._download(url)
        name = hashlib.sha256(url.encode()).hexdigest()[:20] + Path(urlsplit(url).path).suffix
        (self.files / name).write_bytes(body)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO cache VALUES(?,?,?,?)",
                            (url, name, hashlib.sha256(body).hexdigest(), time.time()))
        return body

    def _download(self, url: str) -> bytes:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
            raise EdgarError(f"Refusing to contact a non-SEC address: {url}")
        if self._contact is None:
            self._contact = load_contact()
        headers = {"User-Agent": f"AI Auditor {self._contact}", "Accept-Encoding": "gzip, deflate"}
        for attempt in range(3):
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            # Redirects are refused because they would carry the contact to another host.
            r = self.session.get(url, headers=headers, timeout=60, allow_redirects=False)
            if r.status_code == 200:
                return r.content
            if r.status_code in (403, 429):
                raise EdgarError(f"The SEC refused the request ({r.status_code}). Wait 10 minutes. {url}")
            if r.status_code < 500:
                raise EdgarError(f"The SEC returned {r.status_code} for {url}")
            time.sleep(2 ** attempt)
        raise EdgarError(f"SEC server error after 3 tries: {url}")

    def json(self, url: str, max_age: float | None = None):
        return json.loads(self.get(url, max_age))

    def latest_10k(self, ticker: str) -> Filing:
        ticker = ticker.upper().replace(".", "-")
        companies = self.json("https://www.sec.gov/files/company_tickers.json", 7 * DAY)
        cik = next((c["cik_str"] for c in companies.values() if c["ticker"] == ticker), None)
        if cik is None:
            raise EdgarError(f"No SEC-registered company found for ticker {ticker}")
        subs = self.json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", DAY)
        recent = subs["filings"]["recent"]
        for i, form in enumerate(recent["form"]):
            if form == "10-K":
                return Filing(ticker, subs["name"], cik, recent["accessionNumber"][i], form,
                              recent["filingDate"][i], recent["reportDate"][i], recent["primaryDocument"][i])
        raise EdgarError(f"No recent 10-K found for {ticker}")

    def filing_files(self, filing: Filing) -> list[str]:
        listing = self.json(filing.base_url + "index.json")
        return [f["name"] for f in listing["directory"]["item"]]
