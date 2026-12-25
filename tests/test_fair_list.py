"""The fair test's list: nobody already studied, nobody tied to them, and picked by code alone."""
import csv

import pytest

from phase3 import fair_list
from phase3.choose import Company, Row
from phase3.fair_list import Picker, tie


def who(name="A", filings=None, ein="", phone="", streets=(), names=None):
    return {"cik": 1, "name": name, "filings": filings or {}, "ein": ein, "phone": phone, "streets": set(streets), "names": set(names or {name}), "words": set()}


@pytest.mark.parametrize("a, b, why", [
    ({"filings": {"1": "10-K"}}, {"filings": {"1": "10-K"}}, "a filing in common"),
    ({"filings": {"1": "4"}}, {"filings": {"1": "4"}}, ""), ({"filings": {"1": "SC 13G/A"}}, {"filings": {"1": "SC 13G/A"}}, ""),
    ({"filings": {"1": "SCHEDULE 13D"}}, {"filings": {"1": "SCHEDULE 13D"}}, ""),
    ({"ein": "12"}, {"ein": "12"}, "the same tax number"), ({"names": {"x", "old"}}, {"names": {"y", "old"}}, "the same current or former name"),
    ({"phone": "5551234", "streets": {"1 main"}}, {"phone": "5551234", "streets": {"1 main"}}, "the same phone and address"),
    ({"phone": "5551234", "streets": {"1 main"}}, {"phone": "5551234", "streets": {"2 main"}}, ""),
    ({"streets": {"1 main"}}, {"streets": {"1 main"}}, "")])
def test_what_counts_as_a_tie(a, b, why):
    assert tie(who("A", **a), who("B", **b)) == why


def company(cik):
    return Company(cik, f"C{cik}", ["T"], 2834, "", "Large", True)


def test_a_company_tied_to_a_studied_or_picked_one_is_skipped():
    people = {1: who("C1", ein="studied"), 2: who("C2", ein="new"), 3: who("C3", ein="new"), 4: who("C4", ein="other"), 9: who("C9", ein="x")}
    picker = Picker(lambda c: "changed later" if c.cik == 9 else "", people.get, [who("Old", ein="studied")])
    assert [picker.usable(company(n)) for n in (1, 2, 3, 4, 9)] == [False, True, False, True, False]
    assert picker.tied == ["C1 is skipped: the same tax number with Old", "C3 is skipped: the same tax number with C2"]
    assert dict(picker.reasons) == {"tied to a company already used or picked": 2, "picked": 2, "changed later": 1}


class Listing:
    def __init__(self, companies):
        self.companies = companies

    def raw(self, cik):
        return b"{}" if cik in self.companies else None

    def company(self, cik):
        c = company(cik)
        c.rows = [Row("10-K", f"{cik}-24", "2024-03-01", "2023-12-31", [], True), Row("10-K", f"{cik}-23", "2023-03-01", "2022-12-31", [], True)]
        return c


def test_used_companies_are_never_offered_and_the_random_order_decides(monkeypatch):
    lists = {"draw_order.csv": [7, 5, 3, 8, 1, 2, 6, 4], "excluded.csv": [5], "companies.csv": [3], "corrected.csv": [8]}
    monkeypatch.setattr(fair_list, "ciks", lists.__getitem__)
    monkeypatch.setattr(fair_list, "profile", lambda listing, cik: who(f"C{cik}"))
    groups, summary = fair_list.pick(Listing(range(1, 9)), lambda c: "", lambda *_: None)
    found = fair_list.rows(groups)
    assert [r["cik"] for r in found] == [7, 1, 2, 6, 4]
    assert (found[0]["accession"], found[0]["prior_accession"]) == ("7-24", "7-23")
    assert summary["drawn"]["already used or excluded"] == 3


def test_a_lost_connection_leaves_no_list(monkeypatch, tmp_path):
    for name in ("LIST", "SUMMARY", "LOG"):
        monkeypatch.setattr(fair_list, name, tmp_path / name)
    monkeypatch.setattr(fair_list, "FilingList", lambda path: None)
    monkeypatch.setattr(fair_list, "Edgar", lambda: None)
    monkeypatch.setattr(fair_list.sys, "argv", ["fair_list"])

    def lost(*_):
        raise OSError("no connection")
    monkeypatch.setattr(fair_list, "pick", lost)
    assert fair_list.main() == 1 and not (tmp_path / "LIST").exists() and "Nothing was picked" in (tmp_path / "LOG").read_text(encoding="utf-8")


def test_any_crash_is_saved_and_added_to_the_log(monkeypatch, tmp_path):
    for name in ("LIST", "SUMMARY", "LOG"):
        monkeypatch.setattr(fair_list, name, tmp_path / name)
    monkeypatch.setattr(fair_list, "FilingList", lambda path: None)
    monkeypatch.setattr(fair_list, "Edgar", lambda: None)
    monkeypatch.setattr(fair_list.sys, "argv", ["fair_list"])
    for words in ("first crash of someone@example.com", "second crash"):
        def broken(*_, words=words):
            raise RuntimeError(words)
        monkeypatch.setattr(fair_list, "pick", broken)
        assert fair_list.main() == 1
    text = (tmp_path / "LOG").read_text(encoding="utf-8")
    assert "RuntimeError: first crash of [email]" in text and "RuntimeError: second crash" in text and "Traceback" in text
    assert "example.com" not in text and not (tmp_path / "LIST").exists()


def test_a_picked_list_is_never_replaced(monkeypatch, tmp_path):
    kept = tmp_path / "list.csv"
    kept.write_text("mine", encoding="utf-8")
    monkeypatch.setattr(fair_list, "LIST", kept)
    monkeypatch.setattr(fair_list.sys, "argv", ["fair_list"])
    monkeypatch.setattr(fair_list, "FilingList", lambda path: pytest.fail("it started again"))
    assert fair_list.main() == 0 and kept.read_text(encoding="utf-8") == "mine"


@pytest.mark.skipif(not fair_list.LIST.exists(), reason="the list isn't picked yet")
def test_the_real_list_has_no_company_that_was_used_before():
    with open(fair_list.LIST, encoding="utf-8") as f:
        found = [int(r["cik"]) for r in csv.DictReader(f)]
    assert len(found) == len(set(found)) and not set(found) & {c for name in fair_list.USED for c in fair_list.ciks(name)}
