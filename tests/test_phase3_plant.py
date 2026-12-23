"""Planted errors are drawn, applied, put back and judged by the definitions in PHASE3.md."""
from dataclasses import replace
from decimal import Decimal as D

import pytest

from auditor.checks import CANT
from phase3 import plant
from phase3.plant import CAUGHT, MISSED, NOTHING, Plant, changed, judge, planted, rng
from tests.test_checks import MILLION, company


def line(a, kind, concept, column=0):
    st = a.st[kind]
    row = next(r for r in st.rows if r.concept == "us-gaap_" + concept)
    return st, row, row.cells[column]


def put(a, kind, concept, value, covered="1", column=0):
    """Plant a value (in millions) on one line and judge it."""
    _, row, fact = line(a, kind, concept, column)
    p = Plant("A", kind, row.concept, row.label, fact.fact_id, "5%", str(fact.value), str(D(value) * MILLION), covered)
    before = a.run()
    with planted(a.report, p):
        after = a.run()
    return judge(p, before, after)


@pytest.mark.parametrize("kind, sizes", [("0.5%", {995, 1005}), ("1%", {990, 1010}), ("5%", {950, 1050}), ("20%", {800, 1200})])
def test_percent_changes_go_either_way(kind, sizes):
    fact = replace(line(company(), "balance", "Assets")[2], value=D(1000) * MILLION)
    assert {changed(fact, kind, None, rng(n)) / MILLION for n in range(20)} == sizes


def test_a_change_lost_to_rounding_is_not_a_plant():
    fact = line(company(), "balance", "StockholdersEquity")[2]  # 35 million, printed in whole millions
    assert changed(fact, "0.5%", None, rng(1)) is None
    assert plant.test(None, None, [], Plant("A", "balance", "x", "x", "f", "1%", "35", "", "1"))["result"] == NOTHING


def test_other_changes():
    fact = replace(line(company(), "balance", "Assets")[2], value=D(120) * MILLION)
    older = replace(fact, value=D(90) * MILLION)
    assert {changed(fact, "swapped digits", None, rng(n)) / MILLION for n in range(20)} == {210, 102}
    assert changed(replace(fact, value=D(100) * MILLION), "swapped digits", None, rng(1)) is None  # 010 isn't a number
    assert changed(fact, "wrong sign", None, rng(1)) == -120 * MILLION
    assert changed(fact, "wrong year", older, rng(1)) == 90 * MILLION
    assert changed(fact, "wrong year", None, rng(1)) is None


def test_caught_only_on_a_comparison_that_uses_the_line():
    out = put(company(), "balance", "Assets", 105)
    assert out["result"] == CAUGHT and out["caught_by"] in ("1", "1 2")


def test_uncovered_line_is_missed():
    assert put(company(), "balance", "CashAndCashEquivalentsAtCarryingValue", 20.5, covered="")["result"] == MISSED


def test_covered_line_no_comparison_could_use_counts_as_couldnt_check():
    a = company(rules={})
    assert put(a, "income", "Costs", 55, covered="2")["result"] == CANT
    assert put(a, "income", "Costs", 55, covered="")["result"] == MISSED


def test_already_flagged_comparison_isnt_a_catch():
    assert put(company(Assets=120), "balance", "Assets", 130)["result"] == MISSED


def test_filing_is_put_back():
    a = company()
    _, row, fact = line(a, "balance", "Assets")
    before = [r.label for r in a.run()]
    put(a, "balance", "Assets", 105)
    assert row.cells[0] is fact and [r.label for r in a.run()] == before
    assert fact in a.facts[(fact.concept, fact.context)]


def test_draw_repeats_and_uses_one_line_per_filing():
    a = company()
    first, second = plant.draw(a.report, None, "filing"), plant.draw(a.report, None, "filing")
    assert first == second and len(first) == 8 and len({p.fact_id for p in first[:7]}) == 1
    assert len(plant.draw(a.report, None, "statement")) == 3 * 7 + 1
