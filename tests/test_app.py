"""The desktop app, driven by real requests to its own server. Real filings come from the ten saved companies. Nothing here goes online."""
import http.client
import json
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from decimal import Decimal as D
from functools import partial
from html.parser import HTMLParser
from types import SimpleNamespace

import pytest
import requests
from test_checks import company
from test_download import LISTS, filing_list, tenk

from app import __main__ as start
from app import ai, job as jobs, report as pages, server as servers
from app.job import MESSAGES, Job, code_for, message
from app.server import Server
from app.store import Store
from app import glance
from auditor.checks import CANT, PASS, REVIEW
from auditor.download import COMPANIES
from auditor.edgar import ROOT, Edgar, EdgarError
from auditor.statements import Row
from auditor.xbrl import Fact

EMAIL = "someone@example.com"
TICKERS = "https://www.sec.gov/files/company_tickers.json"
EVIL = "<script>alert(1)</script><img src=x onerror=alert(2)>\"'&"


# --- helpers ---
@contextmanager
def running(**k):
    s = Server(**{"offline": True} | k)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    try:
        yield s
    finally:
        s.end()
        s.server_close()


def send(s, path, body=None, token=None, host=None, raw=None, method=None, **headers):
    c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=30)
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    c.putrequest(method or ("GET" if data is None else "POST"), path, skip_host=True)
    c.putheader("Host", host or s.host)
    if token != "":
        c.putheader("X-Token", token or s.token)
    if data is not None:
        c.putheader("Content-Type", headers.pop("content_type", "application/json"))
        c.putheader("Content-Length", str(len(data)))
    for name, value in headers.items():
        c.putheader(name, value)
    c.endheaders(data)
    r = c.getresponse()
    text = r.read().decode()
    c.close()
    return r.status, json.loads(text) if r.headers.get_content_type() == "application/json" else text, r.headers


def finish(s, ticker, limit=40):
    status, job, _ = send(s, "/api/report", {"ticker": ticker})
    assert status == 200
    end = time.time() + limit
    while not job["error"] and not job["ready"]:
        assert time.time() < end
        time.sleep(0.03)
        job = send(s, "/api/job")[1]
    return job


def report_for(s, ticker):
    job = finish(s, ticker)
    assert job["error"] is None, job
    return send(s, "/api/report")[1]["html"]


class Page(HTMLParser):
    """Reads the report the way a browser would, and notes anything that could run or load something."""

    def __init__(self, text):
        super().__init__()
        self.tags, self.attrs, self.links, self.words, self.bare = set(), set(), [], [], []
        self.cell = None
        self.feed(text)
        self.text = " ".join(" ".join(self.words).split())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.add(tag)
        self.attrs |= set(attrs)
        if tag == "a":
            self.links.append(attrs["href"])
        if tag == "td" and (attrs.get("class") or "").startswith("n"):
            self.cell = {"text": "", "linked": False}
        elif tag == "a" and self.cell is not None:
            self.cell["linked"] = True

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            if self.cell["text"].strip() and not self.cell["linked"]:
                self.bare.append(self.cell["text"])
            self.cell = None

    def handle_data(self, data):
        self.words.append(data)
        if self.cell is not None:
            self.cell["text"] += data


def check_safe(html):
    page = Page(html)
    assert page.tags <= {"header", "p", "h1", "h2", "h3", "ul", "ol", "li", "a", "nav", "section", "details", "summary", "div", "span", "dl", "dt",
                         "dd", "blockquote", "table", "thead", "tbody", "tr", "th", "td", "strong", "br", "footer", "button", "input"}
    assert page.attrs <= {"class", "tabindex", "href", "target", "rel", "title", "id", "aria-label", "role", "scope", "open", "type", "aria-hidden", "data-grow", "data-tall", "placeholder", "hidden"}
    assert page.links and all(u.startswith(("https://www.sec.gov/", "#")) for u in page.links)
    assert not re.search(r"(?i)fraud|\bclean\b", page.text)
    assert "Not an audit opinion or investment advice." in page.text
    return page


def tampered(monkeypatch, change):
    """The real saved filing with something changed in memory, never on disk. `change` gets this year's report."""
    real, seen = jobs.load, []

    def load(edgar, filing):
        report = real(edgar, filing)
        if not seen:
            change(report)
        seen.append(1)
        return report

    monkeypatch.setattr(jobs, "load", load)


def wrong_assets(report):
    """Total assets for this year, made 5% larger wherever the filing uses it."""
    st = next(s for s in report.statements if s.kind == "balance")
    key = ("us-gaap_Assets", st.columns[0])
    swap = {id(f): replace(f, value=f.value * D("1.05")) for f in report.package.facts[key]}
    report.package.facts[key] = [swap[id(f)] for f in report.package.facts[key]]
    for row in st.rows:
        row.cells = [swap.get(id(f), f) for f in row.cells]


class Sec:
    """A pretend SEC: a page, a status code, or an exception for each address."""

    def __init__(self, pages=None, status=None, error=None):
        self.pages, self.status, self.error, self.asked, self.sent = pages or {}, status, error, [], []

    def get(self, url, headers=None, **_):
        self.asked.append(url)
        self.sent.append(headers)
        if self.error:
            raise self.error
        body = self.pages.get(url)
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        return type("R", (), {"status_code": self.status or (200 if body is not None else 404), "content": body})()


@pytest.fixture
def online(monkeypatch, tmp_path):
    """The app as it runs online, against a pretend SEC, with its own empty saved-files folder and settings file."""
    monkeypatch.setattr(jobs, "Edgar", partial(Edgar, data_dir=tmp_path / "data"))
    monkeypatch.setattr(time, "sleep", lambda s, real=time.sleep: real(min(s, 0.03)))
    config = tmp_path / "config.json"

    def go(sec, saved=True):
        if saved:
            config.write_text(json.dumps({"contact_email": EMAIL}), encoding="utf-8")
        return running(offline=False, config=config, session=sec)

    go.config = config
    return go


def listed(*rows, cik=1, ticker="T"):
    return {TICKERS: {"0": {"ticker": ticker, "cik_str": cik}},
            f"{LISTS}CIK{cik:010d}.json": {"name": "T Co", "filings": {"recent": filing_list(*rows), "files": []}}}


# --- who may talk to the server ---
def test_only_this_pc_can_reach_it():
    with running() as s:
        assert s.server_address[0] == "127.0.0.1"
        assert s.address == f"http://127.0.0.1:{s.server_port}/#t={s.token}" and len(s.token) >= 40


def test_every_run_has_its_own_token():
    with running() as a, running() as b:
        assert a.token != b.token
        assert send(b, "/api/state", token=a.token)[0] == 403


@pytest.mark.parametrize("path,body", [("/api/state", None), ("/api/job", None), ("/api/report", None), ("/api/window", None),
                                       ("/api/report", {"ticker": "KO"}), ("/api/contact", {"email": EMAIL}), ("/api/ai", {})])
@pytest.mark.parametrize("wrong", [{"token": ""}, {"token": "wrong"}, {"token": "\xe9"}, {"host": "evil.example"}, {"host": "localhost:80"},
                                   {"Origin": "https://evil.example"}, {"Origin": "null"}])
def test_other_websites_and_programs_are_refused(path, body, wrong):
    with running() as s:
        status, answer, _ = send(s, path, body, **wrong)
        assert status == 403 and answer["error"]["title"] == "Request refused"
        assert s.job is None


def test_a_website_that_points_its_name_here_gets_nothing_at_all():
    with running() as s:
        assert send(s, "/", host=f"evil.example:{s.server_port}")[0] == 403
        assert send(s, "/", token="", Origin="https://evil.example")[0] == 403


def test_the_apps_own_origin_is_accepted():
    with running() as s:
        assert send(s, "/api/state", Origin=f"http://{s.host}")[0] == 200


def test_no_other_site_is_ever_given_permission():
    with running() as s:
        for path in ("/", "/app.js", "/app.css", "/icon.svg", "/api/state", "/nothing"):
            headers = send(s, path)[2]
            assert "Access-Control-Allow-Origin" not in headers
            policy = headers["Content-Security-Policy"]
            assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy
            assert headers["X-Content-Type-Options"] == "nosniff" and headers["Cache-Control"] == "no-store"
        assert send(s, "/api/report", raw=b"", method="OPTIONS")[0] == 501


def test_only_the_four_page_files_are_served():
    with running() as s:
        for path in ("/../config.local.json", "/config.local.json", "/static/app.js", "/app.js/../../__init__.py", "/%2e%2e/job.py", "//etc"):
            assert send(s, path)[0] == 404


@pytest.mark.parametrize("raw,kind", [(b"not json", "application/json"), (b"[]", "application/json"), (b"\xff\xfe", "application/json"),
                                      (b"[" * 1900, "application/json"), (b'{"ticker":"KO"}', "text/plain"), (b"", "application/json"),
                                      (b'{"ticker":"' + b"A" * 3000 + b'"}', "application/json")])
def test_unreadable_requests_are_refused(raw, kind):
    with running() as s:
        assert send(s, "/api/report", raw=raw, content_type=kind)[0] == 400
        assert s.job is None


def test_the_page_loads_nothing_from_outside():
    with running() as s:
        html, css, js = (send(s, p)[1] for p in ("/", "/app.css", "/app.js"))
    assert set(re.findall(r'(?:src|href)="([^"]+)"', html)) == {"/icon.svg", "/app.css", "/app.js"}
    assert not re.search(r"https?://|@import|url\(", css + js)
    assert not re.search(r"(?i)<script>|<style|\sstyle=|\son\w+=", html)  # the security policy would block them
    assert "prefers-reduced-motion" in css
    wanted = set(re.findall(r'\$\("([\w-]+)"\)', js)) - {"flags", "ask-ai", "ai-note"}  # these three are in the report
    assert wanted <= set(re.findall(r'id="([\w-]+)"', html))


def test_the_loading_steps_on_the_page_are_the_real_ones():
    html = (servers.STATIC / "index.html").read_text(encoding="utf-8")
    assert tuple(re.findall(r'class="step">([^<]+)<', html)) == jobs.STEPS


def test_text_and_background_colors_have_enough_contrast():
    css = (servers.STATIC / "app.css").read_text(encoding="utf-8")
    dark, light = (dict(re.findall(r"--([\w-]+):(#\w+)", part)) for part in re.findall(r"(?m)^:root(?:\[data-theme=light\])?\{(.*?)\}", css, re.S))
    assert set(dark) == set(light)

    def bright(c):
        c = c if len(c) == 7 else "#" + "".join(x * 2 for x in c[1:])
        rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(w * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for w, x in zip((0.2126, 0.7152, 0.0722), rgb))

    def contrast(a, b):
        a, b = sorted((bright(a), bright(b)), reverse=True)
        return (a + 0.05) / (b + 0.05)

    for c in (dark, light):
        for text in ("ink", "soft", "accent", "review"):
            assert min(contrast(c[text], c[back]) for back in ("bg", "sheet", "raised")) >= 4.5, text
        assert min(contrast(c["on-accent"], c["accent"]), contrast(c["on-accent"], c["hover"]), contrast(c["review"], c["review-bg"])) >= 4.5
        assert bright(c["bg"]) < 0.85 and bright(c["sheet"]) < 0.95  # never a bright white screen


def test_nothing_on_the_loading_screen_can_move():
    """One turning ring, rows of a fixed height, and no text that arrives later and pushes the rest."""
    css, html = ((servers.STATIC / n).read_text(encoding="utf-8") for n in ("app.css", "index.html"))
    loading = html[html.index('id="loading"'):html.index('id="error"')]
    assert loading.count('class="ring"') == 1 and 'class="note"' not in loading and "hidden>" not in loading.split("\n", 1)[1]
    part = css[css.index("/* loading"):css.index("/* report */")]
    assert re.findall(r"@keyframes (\w+)", part) == ["turn"] and part.count("infinite") == 1
    assert re.search(r"#steps li\{[^}]*height:", part) and re.search(r"#slow\{height:", part) and "scrollbar-gutter:stable" in css


# --- reports from real saved filings ---
def test_coca_colas_report():
    with running() as s:
        job = finish(s, " ko ")
        page = check_safe(send(s, "/api/report")[1]["html"])
    assert job["step"] == 4 and job["ticker"] == "KO" and "COCA COLA" in job["notes"][0] and job["ai"]["state"] == "off"
    assert "COCA COLA CO" in page.text and "for the year ended December 31, 2025" in page.text and "Open the report" in page.text
    assert "Nothing stands out: the 201 numbers we checked agree or are explained." in page.text
    assert "Explained in the report 2" in page.text and "2 not checked" in page.text
    assert "$2,998 million" in page.text and "$3,129 million" in page.text and "−$131 million" in page.text
    assert "revised to conform to the current year presentation" in page.text
    assert not page.bare  # every number in the statements is linked


@pytest.mark.parametrize("ticker", COMPANIES)
def test_every_saved_company(ticker):
    job = Job(ticker, offline=True)
    job.run()
    assert job.error is None
    page = check_safe(job.html)
    report, last_year, results = job.parts
    assert not page.bare
    assert re.findall(r"<h2>([^<]+)</h2>", job.html)[-2:] == ["What we checked", "The numbers"]
    assert all(name in page.text for name in ("Balance sheet", "Income statement", "Cash flow statement"))
    assert [r.number for r in results] == [1, 2, 3, 4, 5] and all(pages.QUESTIONS[n] in page.text for n in range(1, 6))
    shown = [t.shown for _, t in pages.flags(results)]
    assert job.html.count('<details class="flag') == len(shown)
    for r in results:
        for t in r.tests:
            if t.label == CANT:
                assert t.note and " ".join(t.note.split()) in page.text
    printed = [u for u in page.links if "#" in u and u.startswith("https")]
    documents = b"".join([*report.package.documents.values(), *last_year.package.documents.values()])
    for url in dict.fromkeys(u.split("#")[1] for u in printed if ":~:" not in u):
        assert f'id="{url}"'.encode() in documents  # each link lands on a real number


def test_the_bar_and_counts_match_the_checks():
    job = Job("DUK", offline=True)
    job.run()
    count = pages.tally(job.parts[2])
    top = job.html.split("</header>")[0]
    shown = {name: int(n.replace(",", "")) for name, n in re.findall(r"<dt>([^<]+)</dt><dd>([\d,]+)</dd>", top)}
    assert shown == {"Match": count[PASS], "Explained": 24, "Explained by math only": 1, "Worth a look": 0}
    assert count[CANT] == 0  # an outcome that never happened is left out
    assert sum(map(int, re.findall(r'data-grow="(\d+)"', top))) == sum(count.values())


def test_key_figures_are_the_filings_own_and_linked():
    job = Job("KO", offline=True)
    job.run()
    report = job.parts[0]
    for f in glance.figures(report):
        assert any(cell is f.facts[0] for st in report.statements for row in st.rows for cell in row.cells)
        assert [x.context.end.year for x in f.facts] == sorted({x.context.end.year for x in f.facts}, reverse=True)
    part = job.html[job.html.index('id="glance"'):job.html.index('id="checks"')]
    assert part.count('class="big"><a href="https://www.sec.gov/') == part.count('class="big"') == 4


@pytest.mark.parametrize("values,text", [((110, 100), "Up 10.0% from the year before"), ((90, 100), "Down 10.0% from the year before"), ((100, 100), "About the same as the year before"),
                                         ((5, -5), "−$5 the year before"), ((-5, 5), "$5 the year before"), ((5, 0), "$0 the year before"), ((5,), "")])
def test_change_from_the_year_before(values, text):
    assert glance.change([D(v) for v in values]) == text


def test_rounded_amounts():
    assert [glance.short(D(v)) for v in ("47123456789", "-2600000", "999999", "1300000000000")] == ["$47.1 billion", "−$2.6 million", "$999,999", "$1.3 trillion"]


# --- finding a company, recent checks and the theme ---
LISTED = [("AAPL", "Apple Inc."), ("F", "FORD MOTOR CO"), ("BRK-B", "BERKSHIRE HATHAWAY INC"), ("BRK-A", "BERKSHIRE HATHAWAY INC"), ("JPM", "JPMORGAN CHASE & CO"),
          ("APLE", "Apple Hospitality REIT"), ("FORD", "Forward Industries"), ("MCD", "MCDONALDS CORP")]


@pytest.mark.parametrize("text,first", [("apple", "AAPL"), ("aple", "APLE"), ("ford", "FORD"), ("ford motor", "F"), ("brk.a", "BRK-A"), ("berkshire", "BRK-B"),
                                        ("jp morgan", "JPM"), ("McDonald's", "MCD"), ("chase", "JPM")])
def test_a_company_is_found_by_name_or_ticker(text, first):
    assert jobs.search(LISTED, text)[0]["ticker"] == first


def test_search_leaves_out_repeats_and_nonsense():
    assert len(jobs.search(LISTED, "berkshire")) == 1 and jobs.search(LISTED, "zzz") == jobs.search(LISTED, "  ") == jobs.search(LISTED, "<>") == []


def test_search_offers_only_saved_companies_offline():
    with running() as s:
        assert [c["ticker"] for c in send(s, "/api/search?q=coca%20cola")[1]["found"]] == ["KO"]
        assert send(s, "/api/search?q=tesla")[1]["found"] == [] and send(s, "/api/search")[1]["found"] == []
        assert send(s, "/api/search?q=ko", token="wrong")[0] == 403


def test_search_without_the_list_just_finds_nothing(online):
    with online(Sec(error=requests.ConnectionError())) as s:
        assert send(s, "/api/search?q=apple")[1]["found"] == []
    online.config.unlink()
    with online(sec := Sec(), saved=False) as s:
        assert send(s, "/api/search?q=apple")[1]["found"] == [] and not sec.asked


def test_theme_and_recent_checks_are_remembered(tmp_path):
    file = tmp_path / "x" / "app.json"
    with running(store=file) as s:
        assert 'data-theme="dark"' in send(s, "/")[1]
        assert send(s, "/api/theme", {"theme": "light"})[0] == 200 and send(s, "/api/theme", {"theme": '"><script>'})[0] == 400
        finish(s, "KO")
        finish(s, "NOPE")
    with running(store=file) as s:
        assert 'data-theme="light"' in send(s, "/")[1]
        assert send(s, "/api/state")[1]["recent"] == [{"ticker": "KO", "company": "COCA COLA CO", "period": "December 31, 2025", "result": "Nothing stands out", "look": False}]
        send(s, "/api/forget", {})
        assert send(s, "/api/state")[1]["recent"] == []
    assert "@" not in file.read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ["", "[]", "{", '{"theme": 5, "recent": [1]}', '{"recent": 3}'])
def test_a_damaged_memory_file_is_ignored(tmp_path, text):
    file = tmp_path / "app.json"
    file.write_text(text, encoding="utf-8")
    store = Store(file)
    assert store.theme == "dark" and store.recent == []


def test_only_the_newest_companies_are_kept():
    store = Store()
    for n in range(12):
        store.add({"ticker": f"T{n % 10}"})
    assert [r["ticker"] for r in store.recent] == ["T1", "T0", "T9", "T8", "T7", "T6"]


def test_math_only_is_shown_apart_from_explained():
    job = Job("DUK", offline=True)
    job.run()
    heads = re.findall(r"<summary>([^<]+) <span class=\"count\">(\d+)", job.html)
    assert heads == [("Explained in the report", "24"), ("Explained by math only, no note found", "1")]


def test_a_check_that_couldnt_be_made_says_why():
    job = Job("WMT", offline=True)
    job.run()
    fourth, text = job.parts[2][3], Page(job.html).text
    assert fourth.label == CANT and "at year end agree? Couldn’t check" in text and "Couldn't check:" in text
    reasons = {t.note for t in fourth.tests if t.label == CANT} or {fourth.summary}
    assert all(reasons) and all(r in text for r in reasons)


def test_a_changed_number_is_worth_a_look_and_comes_first(monkeypatch):
    tampered(monkeypatch, wrong_assets)
    with running() as s:
        page = check_safe(html := report_for(s, "KO"))
    text = page.text
    assert re.search(r"\d+ of the \d+ numbers we checked (is|are) worth a look\.", text) and "Nothing stands out" not in text
    assert re.search(r'<details class="flag (\w+)">', html)[1] == "review"
    assert "$110,056.8 million" in text and "$104,816 million" in text and "$5,240.8 million" in text  # both numbers and the difference
    assert text.index("worth a look.") < text.index("Worth a look") < text.index("Explained in the report")
    assert 'class="n marked"' in html and "Shaded numbers are worth a look." in text


# --- a flag is a place to look, never a verdict ---
HARSH = re.compile(r"(?i)\b(errors?|fraud\w*|wrong(ly)?|mistak\w*|mistyped|incorrect\w*|misstat\w*|inconsisten\w*|suspicious|needs? review)\b")


def own_words(html):
    """The report without the filing's quoted sentences and line names, and without the one sentence about the app's own mistakes."""
    return Page(re.sub(r"(?s)<blockquote>.*?</blockquote>|<section id=\"numbers\".*?</section>", "", html).replace(pages.TRACK_RECORD, "")).text


@pytest.mark.parametrize("change", [{"Costs": 45}, {"Costs": 200}])
def test_flags_never_use_harsh_words(change):
    a = company(**change)
    results = a.run()
    html = pages.page(a.report, None, results, jobs.explainer()(a.report, None, results))
    assert 'class="label review">Worth a look<' in html and not HARSH.search(own_words(html))


def test_a_real_flagged_report_never_uses_harsh_words(monkeypatch):
    tampered(monkeypatch, wrong_assets)
    with running() as s:
        html = report_for(s, "KO")
    assert not HARSH.search(own_words(html)), HARSH.search(own_words(html))


def test_flags_come_with_the_final_tests_two_numbers():
    """How often flags were not real stands right where the flags are, and matches the published results."""
    results = (ROOT / "phase3" / "fair-results.md").read_text(encoding="utf-8")
    for n, of in (("411", "437"), ("45", "180")):
        assert f"{n} of {of}" in results and f"{n} of {of}" in pages.TRACK_RECORD
    assert "no person checked it" in pages.TRACK_RECORD
    a = company(Costs=45)
    assert pages.TRACK_RECORD in pages.page(a.report, None, a.run())
    a = company()
    assert pages.TRACK_RECORD not in pages.page(a.report, None, a.run())


def test_the_ai_button_is_off(monkeypatch):
    tampered(monkeypatch, wrong_assets)

    def never():
        raise AssertionError("the AI was started")

    with running(model=never) as s:
        html = report_for(s, "KO")
        send(s, "/api/ai", {})
        assert send(s, "/api/job")[1]["ai"]["state"] == "off"
    assert jobs.AI_BUTTON is False and "ask-ai" not in html and "Ask the AI" not in html


def test_many_flags_start_partly_folded():
    a = company(Costs=45)
    results = a.run()
    r, t = next((r, t) for r in results for t in r.tests if t.label == REVIEW)
    r.tests.extend([t] * 9)
    count = pages.tally(results)[REVIEW]
    html = pages.page(a.report, None, results).split('id="checks"')[0]
    assert f"Show {count - pages.FEW} more</summary>" in html and html.count('class="flag review"') == count
    assert " open" not in html  # details start folded away


def test_text_from_a_filing_cant_run_anything(monkeypatch):
    def evil(report):
        wrong_assets(report)
        report.filing = replace(report.filing, company=EVIL)
        for st in report.statements:
            for row in st.rows:
                row.label = EVIL + row.label

    tampered(monkeypatch, evil)
    with running() as s:
        html = report_for(s, "KO")
        assert EVIL.split(">")[0] not in json.dumps(finish(s, EVIL)["notes"])
    page = check_safe(html)
    assert "<script" not in html and "<img" not in html and page.text.count("<script>alert(1)</script>") > 100


def test_evil_explanations_and_links_are_harmless():
    a = company(Costs=45)
    results = a.run()
    found = pages.flags(results)
    n, t = found[0]
    entry = {"check": n, "test": t.name, "period": str(t.period.end), "label": t.shown, "explanation": EVIL, "reason": EVIL + "2", "source": "ai",
             "problem": EVIL, "quotes": [{"text": EVIL, "url": "javascript:alert(3)"}, {"text": "b", "url": 'https://www.sec.gov/"onclick="x'}]}
    html = pages.page(a.report, None, results, [entry])
    check_safe(html)
    assert "suggested by the AI and not confirmed" in html and "javascript:" not in html


def test_only_sec_pages_are_linked():
    assert pages.link("https://www.sec.gov.evil.example/", "x") == "x" and pages.link("http://www.sec.gov/", "x") == "x"
    assert pages.link(None, "<b>") == "&lt;b&gt;" and pages.link("https://www.sec.gov/a", "x").startswith("<a ")


# --- explanations ---
def test_an_explanation_cant_change_a_label_or_add_a_flag():
    a = company(Costs=45)
    results = a.run()
    n, t = pages.flags(results)[0]
    good = {"check": n, "test": t.name, "period": str(t.period.end), "label": t.shown, "explanation": "GOOD"}
    html = pages.page(a.report, None, results, [good | {"label": PASS, "explanation": "RELABELLED"}, good | {"test": "Invented", "explanation": "INVENTED"},
                                                {"nonsense": 1}, good])
    assert "GOOD" in html and "RELABELLED" not in html and "INVENTED" not in html
    assert html.count('<details class="flag') == len(pages.flags(results))


@pytest.mark.parametrize("explain", [None, lambda *a, **k: 1 / 0])
def test_the_report_works_without_the_explanation_code(monkeypatch, explain):
    monkeypatch.setattr(jobs, "explainer", lambda: explain)
    job = Job("KO", offline=True)
    job.run()
    assert job.error is None and "$2,998 million" in job.html and "Amounts moved between lines" in job.html
    assert ("explanation writer stopped (ZeroDivisionError)" in job.html) == (explain is not None)


def model(ask):
    @contextmanager
    def opened():
        yield ask
    return opened


def with_ai(s, limit=60):
    send(s, "/api/ai", {})
    end = time.time() + limit
    while (job := send(s, "/api/job")[1])["ai"]["state"] == "running":
        assert time.time() < end
        time.sleep(0.03)
    return job["ai"]


def labels(html):
    return re.findall(r'<span class="label \w+">([^<]+)</span>', html)


def test_the_ai_only_runs_when_asked_and_changes_no_label(monkeypatch):
    monkeypatch.setattr(jobs, "AI_BUTTON", True)
    tampered(monkeypatch, wrong_assets)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return json.dumps({"passages": [1], "reason": "The filing says some amounts were moved."})

    with running(model=model(ask)) as s:
        before = report_for(s, "KO")
        assert not asked
        done = with_ai(s)
        after = send(s, "/api/report")[1]["html"]
    assert done["state"] == "done" and done["done"] == done["total"] > 0 and asked
    assert labels(before) == labels(after)
    assert "suggested by the AI and not confirmed" in after and "suggested by the AI" not in before


@contextmanager
def no_model():
    raise ai.Unavailable("Another program has a model loaded")
    yield


def broken(prompt):
    raise ai.Unavailable("The AI didn't answer")


@pytest.mark.parametrize("fake,why", [(no_model, "Another program has a model loaded"), (model(broken), "The AI didn't answer"),
                                      (model(lambda p: 1 / 0), "It stopped (ZeroDivisionError)")])
def test_without_the_ai_the_report_stays_as_it_was(monkeypatch, fake, why):
    monkeypatch.setattr(jobs, "AI_BUTTON", True)
    tampered(monkeypatch, wrong_assets)
    with running(model=fake) as s:
        before = report_for(s, "KO")
        done = with_ai(s)
        assert done["state"] == "problem" and done["problem"] == why
        assert send(s, "/api/report")[1]["html"] == before


HELPER = """import json, sys
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    print(json.dumps({"answer": json.loads(line)[::-1]} if "stop" not in line else {"problem": "Another program has a model loaded"}), flush=True)
open(sys.argv[1], "w").write("unloaded")
"""


def test_the_ai_helper_program_answers_and_always_cleans_up(tmp_path):
    """A pretend helper: the real one would load the model."""
    script, mark = tmp_path / "helper.py", tmp_path / "mark"
    script.write_text(HELPER, encoding="utf-8")
    with pytest.raises(ai.Unavailable, match="Another program has a model loaded"):
        with ai.model([sys.executable, str(script), str(mark)]) as ask:
            assert ask("caf\u00e9\nx") == "x\n\u00e9fac"
            ask("stop")
    end = time.time() + 10
    while not mark.exists() and time.time() < end:
        time.sleep(0.05)
    assert mark.exists()


def test_a_helper_that_cant_start_is_reported(tmp_path):
    with pytest.raises(ai.Unavailable, match="couldn't be started"):
        with ai.model([str(tmp_path / "missing.exe")]):
            pass
    with pytest.raises(ai.Unavailable, match="stopped without an answer"):
        with ai.model([sys.executable, "-c", "pass"]):
            pass


# --- messages ---
@pytest.mark.parametrize("typed", ["", "   ", "KO KO", "../x", "ABCDEFGHIJKL", "K\u00d6", "<b>"])
def test_something_that_isnt_a_ticker(typed):
    with running() as s:
        assert finish(s, typed)["error"]["code"] == "bad_ticker"


def test_offline_mode_opens_only_the_ten_saved_companies():
    with running() as s:
        error = finish(s, "MSFT")["error"]
        state = send(s, "/api/state")[1]
        assert send(s, "/api/contact", {"email": EMAIL})[0] == 404
    assert error["code"] == "not_saved" and "KO, WMT" in error["text"]
    assert state["offline"] and state["saved"] == COMPANIES and not state["needs_contact"]


@pytest.mark.parametrize("sec,ticker,code,words", [
    (Sec({TICKERS: {"0": {"ticker": "T", "cik_str": 1}}}), "ZZZZ", "unknown_ticker", "ticker ZZZZ"),
    (Sec(error=requests.ConnectionError("no route")), "T", "no_internet", "internet connection"),
    (Sec(error=requests.Timeout("slow")), "T", "no_internet", "internet connection"),
    (Sec(status=429), "T", "sec_busy", "Wait 10 minutes"),
    (Sec(status=403), "T", "sec_busy", "Wait 10 minutes"),
    (Sec(status=503), "T", "sec_down", "SEC's side"),
    (Sec(status=404), "T", "sec_other", "couldn't be opened"),
    (Sec(listed(tenk(2025, "20-F"))), "T", "no_10k", "T hasn't filed a 10-K"),
])
def test_each_problem_has_its_own_message(online, sec, ticker, code, words):
    with online(sec) as s:
        job = finish(s, ticker)
        assert send(s, "/api/report")[0] == 404  # no partial report
    assert job["error"]["code"] == code and words in job["error"]["text"]
    assert "http" not in job["error"]["text"] and EMAIL not in json.dumps(job)


def test_a_10k_without_machine_readable_numbers(online):
    pages_ = listed(tenk(2025), tenk(2024))
    pages_["https://www.sec.gov/Archives/edgar/data/1/000000000126000001/index.json"] = {"directory": {"item": [{"name": "a.htm"}]}}
    with online(Sec(pages_)) as s:
        assert finish(s, "T")["error"]["code"] == "no_data"


def test_a_10k_whose_statements_cant_be_found(monkeypatch):
    tampered(monkeypatch, lambda report: report.statements.clear())
    with running() as s:
        assert finish(s, "KO")["error"]["code"] == "no_statements"


def test_only_one_year_available(monkeypatch):
    real = Edgar.annual_reports
    monkeypatch.setattr(Edgar, "annual_reports", lambda self, ticker, count: real(self, ticker, 1))
    with running() as s:
        page = check_safe(report_for(s, "KO"))
    assert "Only one 10-K was found for this company" in page.text and "match last year's report? Couldn’t check" in page.text


def test_last_years_10k_without_data(monkeypatch):
    real, seen = jobs.load, []

    def load(edgar, filing):
        seen.append(filing)
        if len(seen) > 1:
            raise EdgarError("KO: this filing has no machine-readable (XBRL) data")
        return real(edgar, filing)

    monkeypatch.setattr(jobs, "load", load)
    job = Job("KO", offline=True)
    job.run()
    assert job.error is None and "Last year&#x27;s 10-K has no machine-readable numbers" in job.html


def test_a_mistake_in_the_app_is_said_plainly(monkeypatch):
    monkeypatch.setattr(jobs, "load", lambda *a: 1 / 0)
    with running() as s:
        error = finish(s, "KO")["error"]
    assert error["code"] == "failed" and "ZeroDivisionError" in error["text"] and "there is no report" in error["text"]


def test_every_message_is_reachable_and_complete():
    codes = {code for _, code in jobs.SIGNS} | {"bad_ticker", "no_internet", "sec_other", "no_statements", "failed"}
    assert codes == set(MESSAGES)
    for code in MESSAGES:
        m = message(code, "KO", "ValueError")
        assert m["title"] and m["text"] and "{" not in m["text"]
    assert code_for(EdgarError("something new")) == "sec_other"


# --- the contact email ---
def test_the_contact_is_asked_for_saved_and_never_shown(online, capfd):
    sec = Sec(listed(tenk(2025, "20-F")))
    with online(sec, saved=False) as s:
        state = send(s, "/api/state")[1]
        assert state["needs_contact"] and "contact email" in state["contact_message"]["title"]
        assert finish(s, "T")["error"]["code"] == "contact" and not sec.asked
        for bad in ("", "someone", "a b@example.com", "\u00e9@example.com", "a@b\nX: y"):
            status, answer, _ = send(s, "/api/contact", {"email": bad})
            assert status == 400 and "doesn't look like an email" in answer["error"]["text"] and (not bad or bad not in answer["error"]["text"])
        assert not online.config.exists()
        answers = [send(s, "/api/contact", {"email": EMAIL}), send(s, "/api/state"), (0, finish(s, "T"), None), send(s, "/api/job")]
        assert answers[0][:2] == (200, {"saved": True}) and not answers[1][1]["needs_contact"]
        assert EMAIL not in json.dumps([a[1] for a in answers])
    assert json.loads(online.config.read_text(encoding="utf-8")) == {"contact_email": EMAIL}
    assert sec.sent and all(EMAIL in h["User-Agent"] for h in sec.sent)  # it goes to the SEC, and nowhere else
    assert all(u.startswith(("https://www.sec.gov/", "https://data.sec.gov/")) for u in sec.asked)
    assert EMAIL not in "".join(capfd.readouterr())


@pytest.mark.parametrize("text", ["", "{", "[]", '{"contact_email": 5}', '{"contact_email": ""}'])
def test_a_damaged_settings_file_asks_again(online, text):
    online.config.write_text(text, encoding="utf-8")
    with online(Sec(), saved=False) as s:
        assert send(s, "/api/state")[1]["needs_contact"]


# --- one report at a time, and closing ---
def test_a_newer_request_replaces_the_older_one(monkeypatch):
    gate, started, real = threading.Event(), threading.Event(), jobs.load

    def load(edgar, filing):
        started.set()
        gate.wait(10)
        return real(edgar, filing)

    monkeypatch.setattr(jobs, "load", load)
    with running() as s:
        send(s, "/api/report", {"ticker": "KO"})
        assert started.wait(10)
        old = s.job
        send(s, "/api/report", {"ticker": "CVR"})
        gate.set()
        end = time.time() + 30
        while not s.job.html and time.time() < end:
            time.sleep(0.03)
        assert old.stopped and not old.html and old.error is None
        assert "CHICAGO RIVET" in s.job.html


def test_closing_the_window_ends_the_app(monkeypatch):
    monkeypatch.setattr(servers, "CLOSE_AFTER", 0.3)
    s = Server(offline=True)
    thread = threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    s.end_with_window()
    window = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10)
    window.request("GET", "/api/window", headers={"X-Token": s.token})
    response = window.getresponse()
    assert response.read(5) == b"open\n"
    time.sleep(1.2)
    assert thread.is_alive() and s.windows == 1  # still open, so still running
    response.close()
    window.close()
    thread.join(5)
    s.server_close()
    assert not thread.is_alive()


def test_an_app_whose_window_never_opened_ends_too(monkeypatch):
    with running() as s:
        assert not s.abandoned()
        monkeypatch.setattr(servers, "OPEN_WITHIN", 0)
        time.sleep(0.02)
        assert s.abandoned()


# --- starting it ---
def test_edge_opens_it_as_an_app_or_the_usual_browser_does(monkeypatch, tmp_path):
    """Neither is really opened here."""
    opened, page = [], "http://127.0.0.1:1/#t=x"
    monkeypatch.setattr(start.subprocess, "Popen", lambda command: opened.append(command))
    monkeypatch.setattr(start.webbrowser, "open", lambda address: opened.append(address) or True)
    monkeypatch.setattr(start, "edge", lambda: tmp_path / "msedge.exe")
    assert start.open_window(page) and opened.pop()[1] == f"--app={page}"
    monkeypatch.setattr(start, "edge", lambda: None)
    assert start.open_window(page) and opened == [page]


def test_a_missing_package_is_said_plainly(monkeypatch):
    said = []
    monkeypatch.setattr(start, "tell", said.append)
    monkeypatch.setitem(sys.modules, "app.server", None)
    assert start.main(["--no-window", "--offline"]) == 1 and "a part it needs is missing" in said[0]


def test_the_real_command_starts_and_answers():
    p = subprocess.Popen([sys.executable, "-m", "app", "--offline", "--no-window"], cwd=ROOT, stdout=subprocess.PIPE, text=True)
    try:
        address = p.stdout.readline().strip()
        base, token = address.split("/#t=")
        assert requests.get(base, timeout=10).text.startswith("<!doctype html>")
        assert requests.get(base + "/api/state", headers={"X-Token": token}, timeout=10).json()["offline"]
    finally:
        p.kill()
        p.wait(10)


def test_the_double_click_file_runs_the_app_without_a_console():
    text = (ROOT / "AI Auditor.cmd").read_text()
    assert 'cd /d "%~dp0"' in text and "pythonw.exe\" -m app" in text and "--offline" not in text


# --- long lists and tag names ---
def test_a_data_tag_is_shown_as_words():
    assert pages.plain("RestrictedCashAndCashEquivalentsNoncurrent") == "Restricted cash and cash equivalents noncurrent"
    for name in ("Cash and cash equivalents", "Goodwill", "PP&E", "Last year's filing"):
        assert pages.plain(name) == name


def test_units_come_from_the_page_not_from_the_rounding():
    """A page in millions with one decimal, and share counts in thousands, look exactly like the page."""
    def statement(*facts):
        rows = [Row(f.concept, 0, f.concept, [f]) for f in facts]
        body = b"".join(f'<ix:nonFraction id="{f.fact_id}">{t}</ix:nonFraction>'.encode() for f, t in zip(facts, texts))
        package = SimpleNamespace(documents={"a.htm": body}, facts={(f.concept, f.context): [f] for f in facts})
        return SimpleNamespace(kind="income", rows=rows), SimpleNamespace(package=package)

    year = object()
    texts = ("4,241.9", "743.0", "532,885")
    st, report = statement(Fact("a", year, D(4241900000), "-5", "USD", "f1"), Fact("b", year, D(743000000), "-5", "USD", "f2"), Fact("c", year, D(532885000), "-3", "shares", "f3"))
    zeros = pages.units(st, report)
    assert zeros == {"USD": 6, "shares": 3}
    assert pages.number(D(-4241900000), "USD", zeros) == "−$4,241.9" and pages.number(D(532885000), "shares", zeros) == "532,885"
    assert pages.units_text(st, zeros) == "Dollars in millions. Share counts in thousands"


def test_the_table_shows_the_exact_number_not_a_rounded_one_from_a_sentence():
    year = object()
    rough, fine, other = Fact("a", year, D(-5300000), "-5", "USD", "f1"), Fact("a", year, D(-5279717), "0", "USD", "f2"), Fact("a", year, D(-9000000), "0", "USD", "f3")
    report = SimpleNamespace(package=SimpleNamespace(facts={("a", year): [rough, fine]}))
    assert pages.exact(report, rough) is fine and pages.exact(report, fine) is fine
    report.package.facts[("a", year)] = [rough, other]  # a different amount is never swapped in
    assert pages.exact(report, rough) is rough


def test_a_report_covering_several_companies_says_so():
    a = company(Costs=45)
    assert pages.SHARED not in pages.page(a.report, None, a.run())
    a.report.statements[0].rows[0].dims = (("dei_LegalEntityAxis", "x_SubsidiaryMember"),)
    assert pages.shared(a.report)


def test_amounts_keep_every_digit():
    for value, shown in (("1405033000", "$1,405.033 million"), ("131000000", "$131 million"), ("5240800", "$5,240,800"), ("34478", "$34,478"), ("1234567891", "$1,234,567,891"),
                         ("0", "$0"), ("-1172687", "−$1,172,687")):
        assert pages.amount(D(value), "USD") == shown


# --- the README ---
def test_the_readme_gives_the_published_results_with_the_warning_beside_them():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    plain = text.replace(",", "")
    results = (ROOT / "phase3" / "fair-results.md").read_text(encoding="utf-8")
    first = (ROOT / "phase3" / "heldout-results.md").read_text(encoding="utf-8")
    for source, numbers in ((results, ("45 of 180", "411 of 437", "49 of 180", "419 of 445", "22 of 180", "64 of 68", "31 of 180", "347 of 369", "3119 of 3385",
                                       "161 of 165", "145 of 165", "150 of 165", "44 of 179", "317 of 343")),
                            (first, ("22 of 108", "100 of 108", "1903 of 2087", "93 of 100", "13 of 55", "22 of 28"))):
        for n in numbers:
            assert n in source and n in plain, n
    tables = [t for t in re.findall(r"(?m)(?:^\|.*\n)+", text) if "False alarms by filing" in t]
    assert len(tables) == 3 and all("no human check" in t.split("\n")[0] and "Wrong individual flags" in t for t in tables)
    assert "**checks-v4 was not shown to be better than checks-v3.**" in text
