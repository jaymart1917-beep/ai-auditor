"""Each check must catch a planted error, pass a sound statement, and admit when it can't tell."""
from datetime import date
from decimal import Decimal as D

import pytest

from auditor.checks import CANT, EXPLAINED, PASS, REVIEW, Auditor
from auditor.edgar import Filing
from auditor.statements import Package, Report, Row, Statement
from auditor.xbrl import Context, Fact

BOTH, CASH = "LiabilitiesAndStockholdersEquity", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
CHANGE = CASH + "PeriodIncreaseDecreaseIncludingExchangeRateEffect"
MILLION = D(10) ** 6


def year(y):
    return Context(date(y, 1, 1), date(y, 12, 31))


def at(y):
    return Context(None, date(y, 12, 31))


def company(y=2025, notes="", rules=None, extra=(), document="", **change):
    """A small sound company, in millions. Pass Concept=value to change this year's number."""
    v = {"Assets": 100, "Liabilities": 60, "StockholdersEquity": 35, "MinorityInterest": 5, BOTH: 100,
         "CashAndCashEquivalentsAtCarryingValue": 20, "Revenues": 90, "Costs": 50, "ProfitLoss": 40, CASH: 23,
         CHANGE: 3, "RestrictedCash": 3, "FlowProfitLoss": 40} | change
    facts, spots = {}, iter(range(10**6))

    def fact(concept, ctx, value, unit="USD"):
        if value is None:
            return None
        f = Fact("us-gaap_" + concept, ctx, D(value) * MILLION, "-6", unit, f"f{next(spots)}")
        facts.setdefault((f.concept, ctx), []).append(f)
        return f

    def row(concept, *cells, total=False):
        return Row(concept, 0, "us-gaap_" + concept, list(cells), is_total=total)

    def both_years(concept, when, tag=None):
        old = {"CashAndCashEquivalentsAtCarryingValue": 20, "CashOpen": 20}.get(concept, v[concept])
        return [fact(tag or concept, when(y), v[concept]), fact(tag or concept, when(y - 1), old)]

    balance = Statement("balance", "BS", [at(y), at(y - 1)], [
        row(c, *both_years(c, at), total=c in ("Assets", BOTH)) for c in
        ("CashAndCashEquivalentsAtCarryingValue", "Assets", "Liabilities", "StockholdersEquity", "MinorityInterest", BOTH)
        if v[c] is not None], role="bs")
    income = Statement("income", "IS", [year(y), year(y - 1)],
                       [row(c, *both_years(c, year)) for c in ("Revenues", "Costs", "ProfitLoss")], role="is")
    opening = v[CASH] - v[CHANGE] if "opening" not in v else v["opening"]
    flow = Statement("cashflow", "CF", [year(y)], [
        row("ProfitLoss", fact("ProfitLoss", year(y), v["FlowProfitLoss"])), row(CHANGE, fact(CHANGE, year(y), v[CHANGE])),
        row(CASH, fact(CASH, at(y - 1), opening)), row(CASH, fact(CASH, at(y), v[CASH]))], role="cf")
    if v["RestrictedCash"] is not None:
        fact("RestrictedCash", at(y), v["RestrictedCash"])
    for concept, ctx, value in extra:
        fact(concept, ctx, value)
    calc = {"bs": {BOTH: [("Liabilities", 1), ("StockholdersEquity", 1), ("MinorityInterest", 1)]},
            "is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1)]}} if rules is None else rules
    filing = Filing("T", "Test Co", 1, f"0000000001-{y % 100:02}-000001", "10-K", "", f"{y}-12-31", "a.htm")
    pack = Package(filing, facts, {}, {}, {}, b"<x/>", {"a.htm": f"<html>{document}</html>".encode()}, {})
    report = Report(filing, {}, [balance, income, flow], pack)
    a = Auditor(report)
    a.rules = {r: {"us-gaap_" + t: [("us-gaap_" + c, D(w)) for c, w in p] for t, p in x.items()} for r, x in calc.items()}
    return a


def test_sound_company_passes_the_first_four():
    a = company()
    assert [r.label for r in (a.balance(), a.subtotals(), a.net_income(), a.cash())] == [PASS] * 4


# Check 1
def test_balance_catches_planted_error():
    assert company(Liabilities=55).balance().label == REVIEW
    assert company(Assets=101 + 1).balance().label == REVIEW


def test_balance_allows_rounding_and_says_so():
    result = company(Liabilities=61).balance()
    assert result.label == PASS and any("rounding" in t.note for t in result.tests)


def test_missing_total_liabilities_is_calculated_and_shown():
    rules = {"bs": {BOTH: [("Payables", 1), ("Debt", 1), ("StockholdersEquity", 1), ("MinorityInterest", 1)]}}
    parts = [(c, at(y), n) for y in (2025, 2024) for c, n in (("Payables", 45), ("Debt", 15))]
    result = company(Liabilities=None, rules=rules, extra=parts).balance()
    assert result.label == PASS
    assert any("45M + 15M = 60M" in t.note for t in result.tests)


def test_balance_without_liabilities_cannot_be_checked_from_parts():
    result = company(Liabilities=None, rules={}).balance()
    assert any(t.label == CANT for t in result.tests)


# Check 2
def test_subtotal_catches_planted_error():
    assert company(Costs=45).subtotals().label == REVIEW


def test_subtotal_with_an_unreported_part_is_not_guessed():
    rules = {"is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1), ("Taxes", -1)]}}
    result = company(Costs=45, rules=rules).subtotals()
    bad = [t for t in result.tests if t.difference]
    assert bad and all(t.label == CANT and "Taxes" in t.note for t in bad)


def test_total_without_a_rule_is_reported_as_unchecked():
    result = company(rules={"is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1)]}}).subtotals()
    assert any(t.label == CANT and "Assets" in t.name for t in result.tests)


# Check 3
def test_net_income_catches_planted_error():
    assert company(FlowProfitLoss=44).net_income().label == REVIEW


def test_net_income_adds_noncontrolling_share_when_only_the_parent_share_is_shown():
    a = company()
    rows = a.st["income"].rows
    profit = rows.pop()
    for concept, share in (("NetIncomeLoss", 38), ("NetIncomeLossAttributableToNoncontrollingInterest", 2)):
        cells = [Fact("us-gaap_" + concept, c.context, D(share) * MILLION, "-6", "USD", None) for c in profit.cells]
        rows.append(Row(concept, 0, "us-gaap_" + concept, cells))
    assert a.net_income().label == PASS
    rows.pop()
    assert a.net_income().label == REVIEW


# Check 4
def test_cash_uses_restricted_cash_from_the_notes():
    result = company().cash()
    assert result.label == PASS and any("restricted cash" in t.note for t in result.tests)


def test_cash_catches_planted_error():
    assert company(CashAndCashEquivalentsAtCarryingValue=12).cash().label == REVIEW
    assert company(opening=10).cash().label == REVIEW


def test_cash_gap_without_restricted_cash_data_is_not_guessed():
    tie = company(RestrictedCash=None).cash().tests[-1]
    assert tie.label == CANT and "3M" in tie.note


# Check 5
def test_unchanged_history_passes_and_changed_history_is_flagged():
    now = company(2025)
    now.last_year = company(2024).report
    assert now.prior_year().label == PASS
    now.last_year = company(2024, Revenues=95).report
    result = now.prior_year()
    assert result.label == REVIEW and [t.name for t in result.tests if t.label == REVIEW] == ["Income statement: Revenues"]


@pytest.mark.parametrize("text, label", [
    ("<p>Certain prior year amounts have been reclassified to conform to the current year presentation.</p>", EXPLAINED),
    ("<p>Nothing was said about any change to last year's figures anywhere in this filing.</p>", REVIEW)])
def test_reclassification_needs_both_the_math_and_the_words(text, label):
    now = company(2025, document=text)
    now.last_year = company(2024, Revenues=95, Costs=55).report  # both moved by 5, profit unchanged
    result = now.prior_year()
    assert result.label == label
    if label == EXPLAINED:
        quote = next(t for t in result.tests if t.label == EXPLAINED).evidence[0]
        assert quote.text in text and "#:~:text=" in quote.url


def test_words_alone_do_not_explain_a_change_in_the_total():
    text = "<p>Certain prior year amounts have been reclassified to conform to the current year presentation.</p>"
    now = company(2025, document=text)
    now.last_year = company(2024, Revenues=95, ProfitLoss=45, FlowProfitLoss=45).report
    assert now.prior_year().label == REVIEW


def test_without_last_years_filing_nothing_is_claimed():
    assert company().prior_year().label == CANT
