"""The downloader, run against a pretend SEC."""
import json

import pytest

from auditor import download
from auditor.edgar import Edgar, EdgarError

LISTS = "https://data.sec.gov/submissions/"


def filing_list(*rows):
    keys = ("form", "accessionNumber", "filingDate", "reportDate", "primaryDocument")
    return {k: [r[i] for r in rows] for i, k in enumerate(keys)}


def tenk(year, form="10-K"):
    return (form, f"0000000001-{year % 100 + 1}-000001", f"{year + 1}-02-01", f"{year}-12-31", "a.htm")


class Sec:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url, **_):
        self.asked.append(url)
        body = self.pages.get(url)
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        return type("R", (), {"status_code": 200 if body is not None else 404, "content": body})()


@pytest.fixture
def make(tmp_path, monkeypatch):
    monkeypatch.setattr("auditor.edgar.MIN_INTERVAL", 0)

    def build(pages):
        tickers = {"0": {"ticker": "BUSY", "cik_str": 7}, "1": {"ticker": "XOM", "cik_str": 2115436}}
        web = Sec({"https://www.sec.gov/files/company_tickers.json": tickers, **pages})
        return Edgar("t@test.invalid", tmp_path, web), web
    return build


def test_busy_filer_is_found_in_older_lists_and_search_stops(make):
    older = [{"name": f"L{y}.json", "filingFrom": f"{y}-01-01", "filingTo": f"{y}-12-31"} for y in (2022, 2024, 2025)]
    e, web = make({
        LISTS + "CIK0000000007.json": {"name": "Busy", "filings": {
            "recent": filing_list(("424B2", "x", "2026-12-01", "", "b.htm")), "files": older}},
        LISTS + "L2025.json": filing_list(tenk(2024)), LISTS + "L2024.json": filing_list(tenk(2023))})
    assert [f.period for f in e.annual_reports("BUSY", 2)] == ["2024-12-31", "2023-12-31"]
    assert list(e.filings("BUSY", 7, "10-K/A", since="2024-02-01")) == []
    assert LISTS + "L2022.json" not in web.asked


def reorganized(source_text):
    empty = {"name": "New Holdings", "filings": {"recent": filing_list(), "files": []}}
    old = {"name": "EXXON MOBIL CORP", "filings": {"recent": filing_list(tenk(2025), tenk(2024)), "files": []}}
    return {LISTS + "CIK0002115436.json": empty, LISTS + "CIK0000034088.json": old,
            "https://www.sec.gov/Archives/edgar/data/2115436/000119312526291990/d71068d8k12b.htm": source_text}


def test_reorganized_company_uses_its_old_registrant(make):
    e, _ = make(reorganized(b"<p>successor to Exxon&nbsp;Mobil <b>Corporation</b></p>"))
    found = e.annual_reports("XOM", 2)
    assert [(f.cik, f.period) for f in found] == [(34088, "2025-12-31"), (34088, "2024-12-31")]


def test_predecessor_must_be_named_in_the_cited_filing(make):
    e, _ = make(reorganized(b"<p>some other company</p>"))
    with pytest.raises(EdgarError, match="doesn't mention"):
        e.annual_reports("XOM", 2)


def test_reference_files_are_followed_only_on_the_sec_site(make):
    base = "https://xbrl.sec.gov/dei/2025/"
    schema = (b'<s><i schemaLocation="more.xsd"/><i schemaLocation="https://xbrl.fasb.org/x.xsd"/>'
              b'<i schemaLocation="gone.xsd"/></s>')
    e, web = make({base + "dei-2025.xsd": schema, base + "more.xsd": b"<s/>"})
    notes = []
    assert download.fetch_taxonomies(e, {base + "dei-2025.xsd"}, notes.append) == 2
    assert len(notes) == 1 and not any("fasb" in u for u in web.asked)


def test_one_failure_does_not_stop_the_rest(make, monkeypatch, tmp_path, capsys):
    e, _ = make({})
    monkeypatch.setattr(download, "Edgar", lambda: e)
    monkeypatch.setattr(download, "DATA", tmp_path)
    monkeypatch.setattr(download, "COMPANIES", ["BUSY", "NONE", "XOM"])
    assert download.main() == 1
    out = capsys.readouterr().out
    assert "[3/3] XOM" in out and "PROBLEM  NONE" in out and "FINISHED" in out
