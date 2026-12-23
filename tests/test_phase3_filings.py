"""The Phase 3 filings download, without the internet."""
import json

import pytest
import requests

from auditor.edgar import EdgarError, Filing
from phase3 import filings


def filing(accession="A", filed="2024-02-20", form="10-K"):
    return Filing("T", "Test Co", 1, accession, form, filed, "2023-12-31", "t.htm")


@pytest.fixture
def go(tmp_path, monkeypatch):
    """Runs the download with a pretend fetch; returns (problems, log, manifest, pauses)."""
    monkeypatch.setattr(filings, "MANIFEST", tmp_path / "filings.json")
    monkeypatch.setattr(filings, "fetch_taxonomies", lambda edgar, queue, log: len(queue))

    def run(rows, fetch, free=10 ** 12):
        monkeypatch.setattr(filings, "fetch_filing", fetch)
        log, pauses = [], []
        problems = filings.run(None, rows, log.append, lambda: free, pauses.append)
        return problems, "\n".join(log), json.loads(filings.MANIFEST.read_text(encoding="utf-8")), pauses
    return run


def test_correction_is_the_first_one_since_the_notice():
    early, same_day, late = (filing(a, d, "10-K/A") for a, d in (("A", "2024-05-16"), ("B", "2024-08-26"), ("C", "2024-10-28")))
    assert filings.correction({early, same_day, late}, "2024-08-26") == same_day
    assert filings.correction({early, late}, "2024-08-26") == late
    assert filings.correction({late, early}, "2025-01-01") == early


def test_unreadable_filing_is_reported_and_the_rest_continue(go):
    def fetch(_, f):
        if f.accession == "A":
            raise EdgarError("no machine-readable data")
        if f.accession == "B":
            raise KeyError("odd file")
        return set()
    problems, log, manifest, _ = go([("tuning", "10-K", filing(a)) for a in "ABC"], fetch)
    assert problems == 2 and log.count("PROBLEM") == 2
    assert [bool(m["problem"]) for m in manifest] == [True, True, False]


def test_missing_prior_year_is_a_note_not_a_problem(go):
    problems, log, manifest, _ = go([("tuning", "10-K", filing()), ("tuning", "year before", None)], lambda *_: set())
    assert problems == 0 and "Note: Test Co has no 10-K" in log and manifest[1]["problem"]


def test_short_connection_loss_is_retried(go):
    tries = []

    def fetch(*_):
        tries.append(1)
        if len(tries) < 3:
            raise requests.ConnectionError("down")
        return set()
    problems, _, _, pauses = go([("tuning", "10-K", filing())], fetch)
    assert problems == 0 and pauses == [10, 30]


@pytest.mark.parametrize("error", [requests.ConnectionError("down"), EdgarError("The SEC refused the request (429)."), OSError("disk full")])
def test_lasting_trouble_stops_the_whole_run(go, error):
    asked = []

    def fetch(_, f):
        asked.append(f.accession)
        raise error
    with pytest.raises(type(error)):
        go([("tuning", "10-K", filing(a)) for a in "AB"], fetch)
    assert "B" not in asked


def test_too_little_disk_space_stops_before_anything_is_fetched(go):
    with pytest.raises(filings.NotEnoughSpace):
        go([("tuning", "10-K", filing())], lambda *_: pytest.fail("fetched"), free=60 * 10 ** 9)
