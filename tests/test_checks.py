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


# --- causes of wrong results found on the ten real companies in Phase 2 ---
def cells(concept, ctx, value, dims=()):
    return [Fact("us-gaap_" + concept, Context(ctx.start, ctx.end, dims), D(value) * MILLION, "-6", "USD", None)]


def test_part_reported_only_by_type_is_added_up():
    rules = {"is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1)]}}
    a = company(rules=rules)
    st = a.st["income"]
    whole = next(r for r in st.rows if r.concept == "us-gaap_Revenues")
    for column in st.columns:
        a.facts.pop(("us-gaap_Revenues", column))
    whole.cells = [None, None]
    for member, value in (("Product", 60), ("Service", 30)):
        dims = (("srt_ProductOrServiceAxis", member),)
        st.rows.append(Row(member, 1, whole.concept, [cells("Revenues", c, value, dims)[0] for c in st.columns], dims=dims))
    profit = [t for t in a.subtotals().tests if "ProfitLoss" in t.name]
    assert [t.label for t in profit] == [PASS, PASS] and len(profit[0].parts) == 3
    st.rows[-1].cells = [cells("Revenues", c, 35)[0] for c in st.columns]
    assert a.subtotals().label == REVIEW


def test_a_notes_formula_never_overrides_the_statements_own():
    rules = {"bs": {BOTH: [("Liabilities", 1), ("StockholdersEquity", 1), ("MinorityInterest", 1)]},
             "note": {BOTH: [("Liabilities", 1), ("CashAndCashEquivalentsAtCarryingValue", 1)]}}
    assert company(rules=rules).subtotals().label == PASS


def test_cash_uses_the_last_change_line_when_some_cash_is_held_for_sale():
    a = company()
    flow = a.st["cashflow"]
    flow.rows.insert(1, Row("Change incl. held for sale", 0, "us-gaap_XPeriodIncreaseDecreaseY", cells("X", year(2025), 9)))
    assert a.cash().label == PASS


def test_restricted_cash_split_into_current_and_long_term():
    extra = [("RestrictedCashAndCashEquivalentsAtCarryingValue", at(2025), 1),
             ("RestrictedCashAndCashEquivalentsNoncurrent", at(2025), 2)]
    assert company(RestrictedCash=None, extra=extra).cash().label == PASS
    extra[1] = ("RestrictedCashAndCashEquivalentsNoncurrent", at(2025), 7)
    assert company(RestrictedCash=None, extra=extra).cash().label == REVIEW


def test_cash_inside_a_business_for_sale_needs_the_companys_own_total():
    extra = [("RestrictedCashNoncurrent", at(2025), 1), ("CashExcludingHeldForSale", at(2025), 21)]
    result = company(RestrictedCash=None, extra=extra).cash()
    assert result.label == EXPLAINED and "includes 2M" in result.tests[-1].note
    assert company(RestrictedCash=None, extra=extra[:1]).cash().label == REVIEW


def test_untied_cash_is_never_an_overall_pass():
    result = company(RestrictedCash=None).cash()
    assert result.label == CANT and "3M" in result.summary


def split_last_year(document=""):
    """Last year showed Costs of 50. This year splits the same amount into Costs 30 and Fees 20."""
    rules = {"is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1), ("Fees", -1)]}}
    now = company(2025, document=document, rules=rules, Costs=30)
    st = now.st["income"]
    st.rows.append(Row("Fees", 0, "us-gaap_Fees", [cells("Fees", c, 20)[0] for c in st.columns]))
    now.last_year = company(2024).report
    return now


def test_split_line_is_explained_by_the_math_and_admits_no_passage_was_found():
    test = next(t for t in split_last_year().prior_year().tests if "Costs" in t.name)
    assert test.label == EXPLAINED and not test.evidence and test.shown == "Explained: Math only, no note found"


def test_split_that_does_not_account_for_every_dollar_is_flagged():
    now = split_last_year()
    now.st["income"].rows[-1].cells = [cells("Fees", c, 15)[0] for c in now.st["income"].columns]
    assert now.prior_year().label == REVIEW


@pytest.mark.parametrize("text", [
    "If the revised estimate of prior period medical costs is less than the previous estimate, we will decrease them.",
    "We will reclassify the affected securities to Level 3 as they were in the prior year and restated.",
    "Prior period segment information is being recast to conform to the current presentation of segments.",
    "Translation adjustments that would be reclassified to income upon sale, the carrying amount of assets held for sale."])
def test_unrelated_sentences_are_not_offered_as_reasons(text):
    test = next(t for t in split_last_year(f"<p>{text}</p>").prior_year().tests if "Costs" in t.name)
    assert not test.evidence


def test_hidden_machine_data_is_never_quoted():
    text = "Certain prior year amounts have been reclassified to conform to the current year presentation."
    test = next(t for t in split_last_year(f"<ix:header><p>{text}</p></ix:header>").prior_year().tests if "Costs" in t.name)
    assert not test.evidence


def test_two_lines_with_the_same_name_are_matched_in_order():
    now = company(2025)
    before = company(2024)
    for a, tags in ((now, ("FeeIncome", "FeeCost")), (before, ("OldFeeIncome", "OldFeeCost"))):
        st = a.st["income"]
        for tag, value in zip(tags, (9, 4)):
            st.rows.append(Row("Strategic capital", 0, "us-gaap_" + tag, [cells(tag, c, value)[0] for c in st.columns]))
    now.last_year = before.report
    assert now.prior_year().label == PASS


def test_a_missing_part_does_not_excuse_an_error_when_other_years_add_up_without_it():
    rules = {"is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1), ("NeverReported", -1)]}}
    a = company(rules=rules)
    assert a.subtotals().label == PASS
    costs = next(r for r in a.st["income"].rows if r.label == "Costs")
    costs.cells[0] = cells("Costs", year(2025), 45)[0]
    assert a.subtotals().label == REVIEW


def test_a_line_left_blank_this_year_does_not_excuse_an_error():
    rules = {"is": {"ProfitLoss": [("Revenues", 1), ("Costs", -1), ("OldFee", -1)]}}
    a = company(rules=rules)
    st = a.st["income"]
    st.rows.append(Row("OldFee", 0, "us-gaap_OldFee", [None, cells("OldFee", year(2024), 5)[0]]))
    next(r for r in st.rows if r.label == "Revenues").cells[1] = cells("Revenues", year(2024), 95)[0]
    assert a.subtotals().label == PASS
    next(r for r in st.rows if r.label == "Costs").cells[0] = cells("Costs", year(2025), 45)[0]
    assert a.subtotals().label == REVIEW


def test_quote_backed_and_math_only_explanations_are_told_apart():
    text = "<p>Certain prior year amounts have been reclassified to conform to the current year presentation.</p>"
    assert split_last_year(text).prior_year().shown == "Explained"
    assert split_last_year().prior_year().shown == "Explained: Math only, no note found"
    extra = [("RestrictedCashNoncurrent", at(2025), 1), ("CashExcludingHeldForSale", at(2025), 21)]
    assert company(RestrictedCash=None, extra=extra).cash().shown == "Explained: Math only, no note found"
    assert company().cash().shown == PASS
