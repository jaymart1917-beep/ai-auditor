from collections import Counter

from phase3.related import OWNERSHIP, ties, words


def firm(name, filings=(), phone="", streets=(), ein=""):
    return {"name": name, "filings": dict(filings), "phone": phone, "streets": set(streets), "ein": ein,
            "names": {name.lower()}, "words": words(name)}


def test_ties_between_a_parent_and_its_subsidiary_are_found():
    parent = firm("Acme Holdings Inc", {"1": "10-K", "2": "8-K"}, "2125550100", {"1 main st 10001"})
    child = firm("Acme Operating Partnership LP", {"1": "10-K"}, "2125550100", {"1 main st 10001"})
    found = ties(parent, child)
    assert len(found) == 4 and "same filings: 1 10-K" in found and "similar name: acme" in found


def test_unrelated_companies_with_common_words_are_not_flagged():
    a, b = firm("First Financial Corp", {"1": "10-K"}, "1"), firm("First National Group", {"2": "10-K"}, "2")
    assert ties(a, b, Counter({"first": 9})) == []
    assert ties(a, b, Counter({"first": 2})) == ["similar name: first"]


def test_ownership_forms_are_told_apart_from_passive_ones():
    assert all(OWNERSHIP.match(f) for f in ("3", "4", "4/A", "5", "SC 13D", "SCHEDULE 13D/A"))
    assert not any(OWNERSHIP.match(f) for f in ("SC 13G", "SCHEDULE 13G/A", "424B5", "10-K", "S-4"))
