"""One test for each general cause found in the 11 flags left by checks-v2, and one that a real error is still flagged there."""
from decimal import Decimal as D

import pytest

from auditor import checks
from auditor.checks import CANT, EXPLAINED, PASS, REVIEW, in_brackets
from tests.test_checks import at, company
from tests.test_checks_v2 import P, RESTATED, line, years

SAID = "<p>Certain prior period amounts have been reclassified to conform to the current period presentation.</p>"
BOTH = "LiabilitiesAndStockholdersEquity"
AFFILIATE = (("srt_LegalEntityAxis", "srt_AffiliatedEntityMember"),)


def dollars(concept, amount, decimals="0", label=None):
    return line(concept, (P, amount), scale=D(1), decimals=decimals, label=label)


def test_moving_amounts_between_lines_cannot_change_total_equity():
    rule = {"Liabilities": [("Payable", 1), ("Warrants", 1)], BOTH: [("Liabilities", 1), ("StockholdersEquity", 1)]}

    def rows(payable, warrants, equity):
        v = {"Payable": payable, "Warrants": warrants, "Liabilities": payable + warrants, "StockholdersEquity": equity,
             BOTH: payable + warrants + equity}
        return [line(c, (at(2024), x)) for c, x in v.items()]
    moved = years(rows(5, 3, 4), rows(6, 2, 4), SAID, rule, kind="balance", columns=[at(2024)])
    assert {moved[c].label for c in ("Payable", "Warrants")} == {EXPLAINED}
    changed = years(rows(6, 3, 3), rows(6, 2, 4), SAID, rule, kind="balance", columns=[at(2024)])
    assert {changed[c].label for c in ("Warrants", "Liabilities", "StockholdersEquity")} == {REVIEW}


def test_moving_amounts_between_lines_cannot_change_net_income():
    rule = {"Operating": [("ProfitLoss", 1), ("FairValue", 1)]}
    found = years([line("ProfitLoss", (P, 8)), line("FairValue", (P, 2)), line("Operating", (P, 10))],
                  [line("ProfitLoss", (P, 9)), line("FairValue", (P, 1)), line("Operating", (P, 10))], SAID, rule, kind="cashflow")
    assert {found[c].label for c in ("ProfitLoss", "FairValue")} == {REVIEW}


@pytest.mark.parametrize("small, label", [(3, EXPLAINED), (2, REVIEW)])
def test_a_small_line_folded_into_another_section_is_followed_to_the_total(small, label):
    """The dropped line sat under a different subtotal, so both that subtotal and the line changed."""
    rule = {"Current": [("Tax", 1), ("Other", 1)], "Total": [("Current", 1), ("Later", 1)]}
    now = [line("Tax", (P, 10)), line("Other", (P, 13)), line("Current", (P, 23)), line("Total", (P, 23))]
    old = [line("Tax", (P, 10)), line("Other", (P, 10)), line("Current", (P, 20)), line("Later", (P, small)), line("Total", (P, 23))]
    found = years(now, old, rules=rule)
    assert found["Other"].label == label and not found["Other"].evidence


@pytest.mark.parametrize("now, label", [(403_000, PASS), (404_000, REVIEW), (403_001, REVIEW)])
def test_a_figure_rounded_to_thousands_among_exact_ones(now, label):
    assert years([dollars("Fees", now)], [dollars("Fees", 403_007)])["Fees"].label == label


def test_a_renamed_line_is_matched_by_its_tag_and_amount_before_its_wording():
    now = [dollars("NewTag", 0, label="Director pay"), dollars("Issued", 403_000, label="Earlier director pay")]
    old = [dollars("Issued", 403_007, label="Director pay")]
    found = years(now, old)
    assert (found["Director pay"].label, found["Earlier director pay"].label) == (CANT, PASS)
    now[1] = dollars("Issued", 350_000, label="Earlier director pay")
    assert REVIEW in {t.label for t in years(now, old).values()}


@pytest.mark.parametrize("printed, brackets", [("<td>(<ix:x id=\"n1\">405</ix:x>)</td>", True), ("<td>( <b><ix:x id=\"n1\">405</ix:x></b></td>", True),
                                               ("<td>(3)</td><td>$ <ix:x id=\"n1\">405</ix:x></td>", False), ("<td>405</td>", None)])
def test_reading_brackets_from_the_page(printed, brackets):
    fact = line("Debt", (P, 5)).cells[0]
    fact = type(fact)(**{**vars(fact), "fact_id": "n1"})
    assert in_brackets(company(document=printed).report, fact) is brackets


@pytest.mark.parametrize("this_year, last_year, label", [(False, False, PASS), (True, False, REVIEW), (None, None, REVIEW)])
def test_an_opposite_sign_counts_as_the_same_only_if_both_pages_print_it_alike(monkeypatch, this_year, last_year, label):
    answers = iter([this_year, last_year])
    monkeypatch.setattr(checks, "in_brackets", lambda report, fact: next(answers))
    assert years([line("Debt", (P, -5))], [line("Debt", (P, 5))], kind="cashflow")["Debt"].label == label


@pytest.mark.parametrize("other, label", [(9, EXPLAINED), (8, REVIEW)])
def test_a_disclosed_change_is_confirmed_by_the_lines_that_can_be_matched(other, label):
    """Loans are split by entity under names that changed, so only the other lines can be compared with the total."""
    def rows(member, reserves, extra, total):
        return [line("Loans", (P, 5), dims=(("srt_LegalEntityAxis", member),)), line("Reserves", (P, reserves)),
                line("Other", (P, extra)), line("Total", (P, total))]
    rule = {"Total": [("Loans", 1), ("Reserves", 1), ("Other", 1)]}
    now = rows("new", 20, other, 40)
    now[0].cells[0] = type(now[0].cells[0])(**{**vars(now[0].cells[0]), "value": D(3_000_000)})
    assert years(now, rows("old", 22, 10, 43), RESTATED, rule)["Reserves"].label == label


def test_part_of_a_restated_line_cannot_be_confirmed():
    rule = {"Total": [("Part", 1), ("Rest", 1)]}

    def rows(part, inside):
        return [line("Part", (P, part)), line("Part", (P, inside), dims=AFFILIATE, label="Affiliate"), line("Rest", (P, 2)), line("Total", (P, part + 2))]
    assert years(rows(6, 3), rows(5, 2), RESTATED, rule)["Affiliate"].label == CANT
    assert years(rows(5, 3), rows(5, 2), RESTATED, rule)["Affiliate"].label == REVIEW  # the line itself didn't change
