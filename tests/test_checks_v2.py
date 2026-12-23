"""One test for each general cause fixed after the tuning run, and one that a real error still gets caught there."""
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

import pytest

from auditor.checks import CANT, EXPLAINED, OWNED_VIE, PASS, REVIEW, Auditor
from auditor import passages
from auditor.statements import Row, Statement, pick_columns
from auditor.xbrl import Context, Fact, Line, Role
from tests.test_checks import CASH, CHANGE, MILLION, at, company, year

VIE = OWNED_VIE
RATE = "EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
HELD = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsDisposalGroup"


def line(concept, *cells, negate=False, dims=(), unit="USD", decimals="-5", scale=MILLION, label=None):
    """cells are (period, amount) pairs."""
    facts = [None if v is None else Fact("us-gaap_" + concept, replace(ctx, dims=dims), D(str(v)) * scale, decimals, unit,
                                         f"x{concept}{i}{dims}") for i, (ctx, v) in enumerate(cells)]
    return Row(label or concept, 0, "us-gaap_" + concept, facts, negate, dims=dims)


def statement(kind, columns, rows, rules):
    """A company whose only interesting statement is this one."""
    a = company(rules={})
    st = Statement(kind, kind, columns, rows, role="x")
    a.report.statements[:] = [s for s in a.report.statements if s.kind != kind] + [st]
    a.st[kind] = st
    a.rules = {"x": {"us-gaap_" + t: [("us-gaap_" + c, D(w)) for c, w in p] for t, p in rules.items()}}
    return a


def subtotal(a, name):
    return [t for t in a.subtotals().tests if t.name.endswith(name)]


Y, P = year(2025), year(2024)


# --- check 2 ---
@pytest.mark.parametrize("owned, label", [(5, PASS), (6, REVIEW)])
def test_a_line_printed_for_a_controlled_entity_is_added(owned, label):
    rows = [line("Fees", (Y, 10)), line("Fees", (Y, owned), dims=VIE), line("Rent", (Y, 7)), line("Revenues", (Y, 22))]
    a = statement("income", [Y], rows, {"Revenues": [("Fees", 1), ("Rent", 1)]})
    assert [t.label for t in subtotal(a, "Revenues")] == [label]


def test_a_line_listed_twice_is_counted_once():
    pieces = [line("Notes", (Y, v), dims=(("us-gaap_PartyAxis", m),)) for v, m in ((9, "a"), (1, "b"))]
    a = statement("income", [Y], [*pieces, *pieces, line("Total", (Y, 10))], {"Total": [("Notes", 1)]})
    assert [t.label for t in subtotal(a, "Total")] == [PASS]


def test_a_part_that_is_not_printed_is_left_out():
    a = statement("cashflow", [Y], [line("Sales", (Y, 8)), line("Total", (Y, 8))], {"Total": [("Sales", 1), ("Costs2", -1)]})
    a.facts[("us-gaap_Costs2", Y)] = [Fact("us-gaap_Costs2", Y, D(3) * MILLION, "-6", "USD", "n1")]
    assert [t.label for t in subtotal(a, "Total")] == [PASS]


def test_a_reversed_sign_in_the_rule_is_read_as_printed_only_if_that_works_every_year():
    def flow(income_last_year, total_last_year):
        return statement("cashflow", [Y, P], [line("Income", (Y, 5), (P, income_last_year)), line("Other", (Y, 2), (P, 1)),
                                              line("Total", (Y, 7), (P, total_last_year))], {"Total": [("Income", -1), ("Other", 1)]})
    assert [t.label for t in subtotal(flow(3, 4), "Total")] == [PASS, PASS]
    assert [t.label for t in subtotal(flow(0, 1), "Total")] == [PASS, PASS]  # last year's was zero, so both readings work
    assert REVIEW in [t.label for t in subtotal(flow(-3, 4), "Total")]  # one year reads normally, so the other is an error


@pytest.mark.parametrize("brackets", [True, False])  # companies print costs with or without brackets
@pytest.mark.parametrize("kind", ["income", "cashflow"])
@pytest.mark.parametrize("changed", [{"Sales": -9}, {"Costs": -2}, {"Total": -7}])
def test_a_wrong_printed_sign_is_still_flagged(kind, changed, brackets):
    v = {"Sales": 9, "Costs": 2, "Total": 7} | changed
    a = statement(kind, [Y, P], [line("Sales", (Y, v["Sales"]), (P, 8)), line("Costs", (Y, v["Costs"]), (P, 3), negate=brackets),
                                 line("Total", (Y, v["Total"]), (P, 5))], {"Total": [("Sales", 1), ("Costs", -1)]})
    assert [t.label for t in subtotal(a, "Total")] == [REVIEW, PASS]


def test_a_gap_is_measured_with_the_signs_that_work_in_another_year():
    a = statement("cashflow", [Y, P], [line("Income", (Y, 5), (P, 3)), line("Other", (Y, 2), (P, 1)), line("Total", (Y, 8), (P, 4))],
                  {"Total": [("Income", -1), ("Other", 1)]})
    assert [(t.label, t.difference) for t in subtotal(a, "Total")] == [(REVIEW, 1 * MILLION), (PASS, 0)]


def test_a_rule_borrowed_from_another_section_that_never_fits_is_not_a_flag():
    a = statement("income", [Y, P], [line("Total", (Y, 7), (P, 4)), line("Part", (Y, 5), (P, 3))], {})
    a.rules = {"note": {"us-gaap_Total": [("us-gaap_Part", D(1))]}}
    assert {t.label for t in subtotal(a, "Total")} == {CANT}


def test_a_restated_quarter_is_not_a_balance_sheet_year():
    quarter = Context(None, date(2025, 9, 30))
    facts = {("a", c): [] for c in (at(2025), quarter, at(2024))} | {("sales", Y): [], ("sales", P): []}
    role = Role("r", "0001 - Statement - BS", [Line("a", 0, "")])
    assert pick_columns(role, facts, instant=True) == [at(2025), at(2024)]


def test_rounding_in_a_long_list_mostly_cancels():
    def total(off):
        rows = [line(f"Part{i}", (Y, 10), decimals="-6") for i in range(30)] + [line("Total", (Y, 300 + off), decimals="-6")]
        return subtotal(statement("income", [Y], rows, {"Total": [(f"Part{i}", 1) for i in range(30)]}), "Total")[0].label
    assert [total(n) for n in (0, 2, 6, 8)] == [PASS, PASS, PASS, REVIEW]  # the worst case would allow 15


def test_the_newest_balance_sheet_date_is_kept_after_a_short_fiscal_year():
    newest = Context(None, date(2025, 9, 30))
    facts = {("a", c): [] for c in (newest, at(2024))} | {("sales", P): []}
    assert pick_columns(Role("r", "BS", [Line("a", 0, "")]), facts, instant=True) == [newest, at(2024)]


# --- check 3 ---
@pytest.mark.parametrize("flow, label", [(40, PASS), (43, REVIEW)])
def test_one_printed_net_income_is_compared_even_under_another_tag(flow, label):
    a = company(MinorityInterest=None, FlowProfitLoss=flow)
    a.st["income"].rows[2].concept = "us-gaap_NetIncomeLossAvailableToCommonStockholdersBasic"
    assert a.net_income().label == label


# --- check 4 ---
def flow_with(*extra, **change):
    a = company(**change)
    a.st["cashflow"].rows[2:2] = list(extra)
    return a


@pytest.mark.parametrize("rate, label", [(2, PASS), (9, REVIEW)])
def test_the_exchange_rate_line_can_follow_the_change_in_cash(rate, label):
    a = flow_with(line(RATE, (Y, rate)), opening=18)  # 18 + 3 + 2 = 23
    assert next(t for t in a.cash().tests if t.name.startswith("Opening")).label == label


def test_cash_of_discontinued_operations_printed_separately():
    a = flow_with(line(HELD, (at(2024), 4)), line(HELD, (at(2025), 1)), opening=17)  # 17 + 4 + 3 - 1 = 23
    assert next(t for t in a.cash().tests if t.name.startswith("Opening")).label == PASS


def test_closing_cash_printed_once_uses_last_years_balance():
    a = company()
    a.st["cashflow"].rows.pop(2)
    tests = a.cash().tests
    assert [t.label for t in tests] == [PASS, PASS] and tests[0].parts[0].fact.value == 20 * MILLION


def test_the_reconciliation_printed_under_the_cash_flow_statement():
    a = company(RestrictedCash=None)
    a.st["cashflow"].rows += [line("CashOnly", (at(2025), 20)), line("FundsHeldForClients", (at(2025), 3))]
    assert a.cash().label == PASS


def test_cash_of_controlled_entities():
    a = company(RestrictedCash=None)
    concept = "us-gaap_CashAndCashEquivalentsAtCarryingValue"
    ctx = replace(at(2025), dims=VIE)
    a.facts[(concept, ctx)] = [Fact(concept, ctx, 3 * MILLION, "-6", "USD", "v1")]
    assert a.cash().label == PASS


@pytest.mark.parametrize("again, label", [(20, PASS), (25, REVIEW)])
def test_cash_repeated_under_the_cash_flow_statement(again, label):
    a = company()
    a.st["cashflow"].rows.append(line("CashAndCashEquivalentsAtCarryingValue", (at(2025), again)))
    assert a.cash().label == label


@pytest.mark.parametrize("only_cash, label", [(20, PASS), (17, REVIEW)])
def test_cash_lines_listed_under_the_cash_flow_statement(only_cash, label):
    a = company()
    flow, last, before = a.st["cashflow"], at(2025), at(2024)
    flow.columns = [year(2025), year(2024)]
    for r in flow.rows:
        r.cells.append(None)
    flow.rows += [line("CashOnly", (last, only_cash), (before, 18)), line("RestrictedCashOnly", (last, 3), (before, 2)),
                  line(CASH, (last, 23), (before, 20))]
    assert a.cash().label == label


# --- check 5 ---
def years(now, old, document="", rules=None, old_rules=None, kind="income", columns=None):
    """This year's filing and last year's, compared on one statement."""
    a, b = company(document=document), company(2024)
    column = (columns or [P])[0]
    for x, rows, r in ((a, now, rules), (b, old, old_rules or rules)):
        x.report.statements[:] = [Statement(kind, kind, [column], rows, role="x")]
        x.st = {kind: x.report.statements[0]}
        x.rules = {"x": {"us-gaap_" + t: [("us-gaap_" + c, D(w)) for c, w in p] for t, p in (r or {}).items()}}
    a.last_year, a._last = b.report, b
    original = Auditor.__init__

    class Known(Auditor):  # keeps the rules set above, which a fresh Auditor would read from the filing
        def __init__(self, report, last_year=None):
            original(self, report, last_year)
            self.rules = b.rules if report is b.report else a.rules
    import auditor.checks as checks
    checks.Auditor, kept = Known, checks.Auditor
    try:
        return {t.name.split(": ", 1)[1]: t for t in a.prior_year().tests}
    finally:
        checks.Auditor = kept


def test_the_same_printed_number_with_the_opposite_tag_sign():
    t = years([line("Debt", (P, 5), negate=True)], [line("Debt", (P, -5))], kind="cashflow")["Debt"]
    assert t.label == PASS
    assert years([line("Debt", (P, 6), negate=True)], [line("Debt", (P, -5))], kind="cashflow")["Debt"].label == REVIEW


def test_thousands_left_out_of_last_years_data():
    t = years([line("Tax", (P, 6.042))], [line("Tax", (P, 6042), scale=D(1), decimals="0")])["Tax"]
    assert t.label == EXPLAINED and not t.evidence


@pytest.mark.parametrize("old, label", [(15_674_701, PASS), (15_690_000, REVIEW)])
def test_first_filing_to_round_to_thousands(old, label):
    now = line("Assets2", (P, 15_674), scale=D(1000), decimals="-3")
    assert years([now], [line("Assets2", (P, old), scale=D(1), decimals="INF")])["Assets2"].label == label


@pytest.mark.parametrize("words, eps, label", [
    ("On May 5, the company completed a 1-for-10 reverse stock split.", "3.81", EXPLAINED),
    ("The board approved a one-for-ten reverse stock split.", "3.81", EXPLAINED),
    ("The board approved a one-for-ten reverse stock split.", "3.10", REVIEW),
    ("The board met ten times during the year to discuss strategy.", "3.81", REVIEW)])
def test_reverse_split_stated_in_words(words, eps, label):
    def row(v):
        return line("EarningsPerShareBasic", (P, v), unit="USD/shares", scale=D(1), decimals="2")
    assert years([row(eps)], [row("0.38")], document=f"<p>{words}</p>")["EarningsPerShareBasic"].label == label


def test_a_dropped_line_folded_into_another():
    old = [line("OtherIncome", (P, 5.69), decimals="-3"), line("DebtCost", (P, -0.308), decimals="-3")]
    new = line("OtherIncome", (P, 5.382), decimals="-3")
    assert years([new], old)["OtherIncome"].label == EXPLAINED
    assert years([line("OtherIncome", (P, 5.3), decimals="-3")], old)["OtherIncome"].label == REVIEW


RESTATED = "<p>All 2024 periods presented herein have been retrospectively adjusted to reflect the new standard.</p>"
RULE = {"Total": [("Part", 1), ("Rest", 1)]}


@pytest.mark.parametrize("document, part, label", [
    (RESTATED, 6, EXPLAINED),       # disclosed, and 6 + 2 = 8
    (RESTATED, 6.5, REVIEW),        # disclosed, but this line breaks the subtotal
    ("", 6, REVIEW),                # adds up, but the filing says nothing
    ("<p>The new standard should be applied retrospectively to all prior periods presented.</p>", 6, REVIEW),
    ("<p>We entered into an amended and restated agreement with our previous lender in 2024.</p>", 6, REVIEW)])
def test_a_disclosed_restatement_must_also_add_up(document, part, label):
    now = [line("Part", (P, part), decimals="-5"), line("Rest", (P, 2)), line("Total", (P, 8))]
    old = [line("Part", (P, 5)), line("Rest", (P, 2)), line("Total", (P, 7))]
    assert years(now, old, document, RULE)["Part"].label == label


def test_a_reclassification_sentence_cannot_explain_a_change_in_net_income():
    text = "<p>Certain prior period amounts in the consolidated statements of operations have been reclassified.</p>"
    rule = {"ProfitLoss": [("Part", 1), ("Rest", 1)]}
    now = [line("Part", (P, 6)), line("Rest", (P, 2)), line("ProfitLoss", (P, 8))]
    old = [line("Part", (P, 5)), line("Rest", (P, 2)), line("ProfitLoss", (P, 7))]
    assert years(now, old, text, rule)["ProfitLoss"].label == REVIEW


def test_a_new_subtotal_is_looked_through():
    now = [line("Capex", (P, 9)), line("Continuing", (P, 9)), line("Stopped", (P, 1)), line("Total", (P, 10))]
    old = [line("Capex", (P, 10)), line("Total", (P, 10))]
    found = years(now, old, rules={"Total": [("Continuing", 1), ("Stopped", 1)], "Continuing": [("Capex", 1)]},
                  old_rules={"Total": [("Capex", 1)]})
    assert found["Capex"].label == EXPLAINED


def test_a_note_with_another_amount_is_not_a_mismatch_but_a_near_miss_is():
    def compared(noted):
        a, b = company(), company(2024, extra=[("Deposit", year(2024), noted)])
        a.last_year = b.report
        a.report.statements[:] = [Statement("income", "IS", [P], [line("Deposit", (P, 100))])]
        a.st, b.report.statements[1].columns = {"income": a.report.statements[0]}, [P]
        return next(t for t in a.prior_year().tests if t.name.endswith("Deposit")).label
    assert [compared(100), compared(95), compared(1)] == [PASS, REVIEW, CANT]


def test_balance_sheet_grossed_up_needs_a_quote():
    both = "LiabilitiesAndStockholdersEquity"
    rule = {"Assets": [("Tax", 1), ("Cash2", 1)], both: [("Owed", 1), ("StockholdersEquity", 1)]}

    def rows(tax, owed):
        return [line("Tax", (at(2024), tax)), line("Cash2", (at(2024), 5)), line("Assets", (at(2024), tax + 5)),
                line("Owed", (at(2024), owed)), line("StockholdersEquity", (at(2024), 4)), line(both, (at(2024), owed + 4))]
    text = "<p>We have reclassified certain prior year amounts to conform to current year presentation.</p>"
    for document, label in ((text, EXPLAINED), ("", REVIEW)):
        found = years(rows(4, 5), rows(3, 4), document, rule, kind="balance", columns=[at(2024)])
        assert {found[n].label for n in ("Tax", "Assets", "Owed", both)} == {label}


def test_unrelated_sentences_are_not_quoted():
    text = ("<p>A material weakness could mean a misstatement in our previously restated interim statements is missed.</p>"
            "<p>Components of accumulated other comprehensive (loss) income were reclassified in the prior year statements.</p>")
    assert passages.reasons(company(document=text).report) == []
