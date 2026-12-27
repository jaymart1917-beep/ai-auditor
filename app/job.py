"""One report, step by step. Every failure ends in a message a person can act on."""
from __future__ import annotations

import importlib.util
import re
import secrets
import threading
import time
from pathlib import Path

import requests

from auditor.checks import Auditor
from auditor.download import COMPANIES
from auditor.edgar import CONFIG, DAY, Edgar, EdgarError, load_contact
from auditor.statements import load

from . import ai, report as pages

STEPS = ("Find the report", "Read the numbers", "Compare them", "Write it up")
TICKER = re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,9}")
AI_BUTTON = False  # off: in the trial, most reasons the AI suggested had nothing to do with the number. Code writes the explanations

MESSAGES = {
    "bad_ticker": ("We couldn't find that company", "Type a company's name and pick it from the list, or type its ticker, such as KO or BRK-B."),
    "unknown_ticker": ("Ticker not found", "The SEC's list has no company with the ticker {ticker}. Check the spelling and try again."),
    "no_internet": ("Couldn't reach the SEC", "Check your internet connection, then try again."),
    "sec_busy": ("The SEC is limiting requests", "Wait 10 minutes, then try again."),
    "sec_down": ("The SEC's website isn't working right now", "The problem is on the SEC's side. Try again later."),
    "sec_other": ("The SEC's website gave an unexpected answer", "A file this report needs couldn't be opened. Try again later."),
    "no_10k": ("No 10-K found", "{ticker} hasn't filed a 10-K. Many foreign companies and funds file other forms, which this app doesn't read."),
    "no_data": ("This 10-K can't be read", "It has no machine-readable numbers, so none of the checks could be made."),
    "no_statements": ("This 10-K can't be read", "None of the three statements were found in its machine-readable data."),
    "contact": ("A contact email is needed", "The SEC asks automated tools for one."),
    "not_saved": ("Not saved on this PC", "This is offline mode. It has only these companies: " + ", ".join(COMPANIES) + "."),
    "failed": ("The report couldn't be made", "Something in this app went wrong ({kind}). Nothing was guessed or left out quietly: there is no report."),
}
SIGNS = (("No SEC-registered company", "unknown_ticker"), ("No 10-K found", "no_10k"), ("refused the request", "sec_busy"),
         ("server error", "sec_down"), ("contact email", "contact"), ("machine-readable", "no_data"), ("Not in the cache", "not_saved"))


class Problem(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Stopped(Exception):
    """A newer request replaced this one."""


def code_for(e: Exception) -> str:
    if isinstance(e, Problem):
        return e.code
    if isinstance(e, requests.RequestException):
        return "no_internet"
    if isinstance(e, EdgarError):
        return next((code for sign, code in SIGNS if sign in str(e)), "sec_other")
    return "failed"


def message(code: str, ticker: str = "", kind: str = "") -> dict:
    title, text = MESSAGES[code]
    return {"code": code, "title": title, "text": text.format(ticker=ticker, kind=kind)}


def contact(config: Path) -> str:
    try:
        return load_contact(config)
    except (EdgarError, ValueError, AttributeError):  # missing, empty or damaged: ask for it again
        raise Problem("contact") from None


def explainer():
    """The explanation writer, or None if this copy of the project doesn't have it."""
    try:
        from explain.run import explain_report
        return explain_report
    except ImportError:
        return None


def has_explainer() -> bool:
    try:
        return importlib.util.find_spec("explain.run") is not None
    except ImportError:
        return False


def company_list(config: Path = CONFIG, offline: bool = False, session=None) -> list[tuple[str, str]]:
    """Every ticker and company name in the SEC's list, which starts with the largest. The copy on this PC is used for a week."""
    edgar = Edgar(offline=True) if offline else Edgar(contact(config), session=session)
    try:
        listed = [(str(c["ticker"]), str(c.get("title", ""))) for c in edgar.json("https://www.sec.gov/files/company_tickers.json", 7 * DAY).values()]
    finally:
        edgar.db.close()
    return [c for c in listed if c[0] in COMPANIES] if offline else listed


def search(listed: list[tuple[str, str]], text: str, most: int = 6) -> list[dict]:
    """The exact ticker first, then names and tickers that start with the text, then names with a word that does."""
    def simple(s):
        return " ".join(re.findall(r"[a-z0-9]+", s.lower().replace("'", "").replace(".", "")))

    code, name = text.strip().upper().replace(".", "-"), simple(text)
    if not name:
        return []
    ranked = []
    for place, (ticker, company) in enumerate(listed):
        title = simple(company)
        rank = 0 if ticker == code else 1 if f"{title} ".startswith(f"{name} ") else 2 if title.replace(" ", "").startswith(name.replace(" ", "")) or ticker.startswith(code) else 3 if f" {name}" in title else None
        if rank is not None:
            ranked.append((rank, place, ticker, company))
    seen, out = set(), []
    for rank, _, ticker, company in sorted(ranked):
        if rank and company in seen:  # other share classes of a company already listed
            continue
        seen.add(company)
        out.append({"ticker": ticker, "company": company, "exact": rank == 0})
    return out[:most]


class Job:
    """Runs in its own thread. The page asks for `status()` while it works, then for the finished report."""
    turn = threading.Lock()  # one at a time, so two reports never double the request rate the SEC sees

    def __init__(self, ticker: str, config: Path = CONFIG, offline: bool = False, session=None, model=ai.model, done=None):
        self.id = secrets.token_hex(8)
        self.ticker = ticker.strip().upper()
        self.config, self.offline, self.session, self.model = config, offline, session, model
        self.step, self.notes, self.started, self.seconds = 0, [""] * len(STEPS), time.monotonic(), None
        self.error: dict | None = None
        self.stopped = False
        self.done = done  # called with a short line about the finished report
        self.html = ""
        self.ai = {"state": "off", "done": 0, "total": 0, "problem": ""}

    def start(self) -> "Job":
        threading.Thread(target=self.run, daemon=True).start()
        return self

    def status(self) -> dict:
        return {"id": self.id, "ticker": self.ticker, "step": self.step, "notes": self.notes, "error": self.error,
                "ready": bool(self.html), "seconds": round(self.seconds or time.monotonic() - self.started), "ai": self.ai}

    def run(self) -> None:
        with Job.turn:
            try:
                self._make()
            except Stopped:
                return
            except Exception as e:  # shown as a message, never as an empty or partial report
                self.error = message(code_for(e), self.ticker, type(e).__name__)
            finally:
                self.seconds = time.monotonic() - self.started

    def _edgar(self) -> Edgar:
        edgar = Edgar(offline=True) if self.offline else Edgar(contact(self.config), session=self.session)
        get = edgar.get

        def watched(url, max_age=None):
            if self.stopped:
                raise Stopped
            return get(url, max_age)

        edgar.get = watched
        return edgar

    def _make(self) -> None:
        if not TICKER.fullmatch(self.ticker):
            raise Problem("bad_ticker")
        if self.offline and self.ticker not in COMPANIES:
            raise Problem("not_saved")
        edgar = self._edgar()
        try:
            self._read(edgar)
        finally:
            edgar.db.close()

    def _read(self, edgar: Edgar) -> None:
        filings = edgar.annual_reports(self.ticker, 2)
        self._next(f"{filings[0].company}, year ended {pages.day(filings[0].period)}")
        report, last_year, notice = load(edgar, filings[0]), None, ""
        if not report.statements:
            raise Problem("no_statements")
        if len(filings) < 2:
            notice = "Only one 10-K was found for this company, so last year's numbers couldn't be compared."
        else:
            try:
                last_year = load(edgar, filings[1])
            except EdgarError as e:
                if code_for(e) != "no_data":
                    raise
                notice = "Last year's 10-K has no machine-readable numbers, so last year's numbers couldn't be compared."
        self._next(", ".join(pages.NAMES[s.kind] for s in report.statements))
        results = Auditor(report, last_year).run()
        self._next(f"{sum(len(r.tests) for r in results)} comparisons")
        self.parts = (report, last_year, results)
        self.notice = notice
        entries, problem = [], ""
        explain = explainer()
        if explain:
            try:
                entries = explain(report, last_year, results)
            except Exception as e:  # the checks' own notes still explain each flag
                problem = f"The explanation writer stopped ({type(e).__name__}), so the checks' own notes are shown."
        self._write(entries, problem)
        self.step = len(STEPS)
        if self.done:
            look = pages.tally(results)[pages.REVIEW]
            self.done({"ticker": self.ticker, "company": report.filing.company, "period": pages.day(report.filing.period),
                       "result": f"{look} worth a look" if look else "Nothing stands out", "look": bool(look)})

    def _next(self, note: str) -> None:
        if self.stopped:
            raise Stopped
        self.notes[self.step] = note
        self.step += 1

    def _write(self, entries: list[dict], problem: str = "") -> None:
        self.html = pages.page(*self.parts, entries, " ".join(filter(None, (self.notice, problem))),
                               offer_ai=AI_BUTTON and has_explainer(), offline=self.offline)

    # --- the optional AI: only while AI_BUTTON is on, and only when the reader asks for it ---
    def start_ai(self) -> None:
        if AI_BUTTON and self.html and self.ai["state"] in ("off", "problem"):
            self.ai = {"state": "running", "done": 0, "total": 0, "problem": ""}
            threading.Thread(target=self.run_ai, daemon=True).start()

    def run_ai(self) -> None:
        """Adds the AI's suggestions to the finished report. Labels, numbers and order come from the checks and don't change."""
        def progress(done, total):
            if self.stopped:
                raise Stopped
            self.ai = self.ai | {"done": done, "total": total}

        try:
            explain = explainer()
            if explain is None:
                raise ai.Unavailable("The explanation writer isn't installed")
            answered, failed = [], []
            with self.model() as model:
                def ask(prompt):  # explain_report carries on after a failed call, so failures are kept here
                    try:
                        answered.append(model(prompt))
                        return answered[-1]
                    except Exception as e:
                        failed.append(e)
                        raise

                entries = explain(*self.parts, ask=ask, progress=progress)
            if failed and not answered:
                raise failed[0]
            self._write(entries)
            self.ai = self.ai | {"state": "done"}
        except ai.Unavailable as e:
            self.ai = self.ai | {"state": "problem", "problem": str(e)}
        except Stopped:
            pass
        except Exception as e:
            self.ai = self.ai | {"state": "problem", "problem": f"It stopped ({type(e).__name__})"}
