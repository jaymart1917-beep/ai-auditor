"""One test for each general cause behind check 5's wrong flags (CHECK5.md), each with a wrong number that must still be flagged."""
import json
from dataclasses import replace
from decimal import Decimal as D

import pytest

from auditor import passages
from auditor.checks import CANT, EXPLAINED, PASS, REVIEW
from auditor.statements import Statement, use_own_copies
from tests.test_checks import at, company
from tests.test_checks_v2 import P, line, years
from tests.test_checks_v3 import SAID, dollars

CORRECTED = "<p>The Company corrected such errors in its consolidated financial statements for all prior periods.</p>"
RULE = {"Total": [("Part", 1), ("Rest", 1)]}
CASH, CHANGE = "CashAndRestrictedCash", "CashPeriodIncreaseDecrease"


@pytest.mark.parametrize("interest, label", [(126, PASS), (130, REVIEW)])
def test_two_lines_that_swapped_their_tags_are_matched_by_wording(interest, label):
    now = [dollars("A", interest, label="Interest paid"), dollars("B", 13, label="Taxes paid")]
    old = [dollars("B", 126, label="Interest paid"), dollars("A", 13, label="Taxes paid")]
    found = years(now, old)
    assert (found["Interest paid"].label, found["Taxes paid"].label) == (label, PASS)


def test_a_tag_that_moved_to_a_new_line_is_not_compared_with_the_old_line():
    now = [dollars("Costs", 900, label="Property costs"), dollars("Other", 5000, label="Total other costs")]
    old = [dollars("Costs", 5000, label="Total other costs")]
    found = years(now, old)
    assert (found["Property costs"].label, found["Total other costs"].label) == (CANT, PASS)
    now[1] = dollars("Other", 5100, label="Total other costs")  # last year's line isn't there with its amount, so the tag decides
    assert years(now, old)["Property costs"].label == REVIEW


@pytest.mark.parametrize("said, total, label", [(CORRECTED, 13, EXPLAINED), (CORRECTED, 12, REVIEW), ("", 13, REVIEW),
                                                (CORRECTED.replace("corrected", "may have corrected"), 13, REVIEW)])
def test_a_corrected_error_explains_a_change_only_if_the_sums_agree(said, total, label):
    now = [line("Part", (P, 10)), line("Rest", (P, 3)), line("Total", (P, total))]
    old = [line("Part", (P, 9)), line("Rest", (P, 3)), line("Total", (P, 12))]
    assert years(now, old, said, RULE)["Part"].label == label


@pytest.mark.parametrize("total, label", [(13, EXPLAINED), (12, REVIEW)])
def test_a_general_reclassification_needs_the_line_and_its_total_to_agree(total, label):
    now = [line("Part", (P, 10)), line("Rest", (P, 3)), line("Total", (P, total))]
    old = [line("Part", (P, 9)), line("Rest", (P, 3)), line("Total", (P, 12))]
    found = years(now, old, SAID, RULE, kind="cashflow")
    assert found["Part"].label == label
    assert years(now, old, "", RULE, kind="cashflow")["Part"].label == REVIEW


@pytest.mark.parametrize("text, counts", [
    ("Certain prior period amounts have been reclassified to conform to the current presentation.", True),
    ("Certain reclassifications have been made to the 2024 financial statements to conform to the current presentation.", True),
    ("Under the previously disclosed Amended and Restated Employment Agreement, dated May 1, 2024, the executive is paid monthly.", False),
    ("Under the Restated Articles of Incorporation, dividends of prior periods accumulate until they are paid.", False),
    ("Under the new lease standard, amounts in prior periods were not restated.", False)])
def test_only_sentences_about_changed_figures_are_quoted(text, counts):
    assert bool(passages.reasons(company(document=f"<p>{text}</p>").report)) is counts


@pytest.mark.parametrize("text, counts", [
    ("The Company corrected such errors in its consolidated financial statements for the year ended December 31, 2024.", True),
    ("Errors in the accounting for warrants led to the restatement of the Company's Annual Report for 2024.", True),
    ("The Company corrected such errors in its consolidated financial statements for the year ended December 31, 2019.", False),
    ("The Company corrected errors in its financial statements for the quarter ended June 30, 2024.", False),
    ("Errors could lead to the restatement of our Annual Report for 2024.", False),
    ("Indicate by check mark whether the financial statements reflect the correction of an error in the 2024 financial statements.", False)])
def test_a_corrected_error_has_to_be_in_a_year_the_filing_shows(text, counts):
    assert bool(passages.restatements(company(document=f"<p>{text}</p>").report, "income", False)) is counts


def test_a_search_is_made_once_and_its_answer_can_be_cut_safely():
    report = company(document=SAID).report
    passages.reasons(report).clear()
    assert len(passages.reasons(report)) == 1


SHARES = "<p>All per-share amounts were updated to reflect the retrospective effect of the 5% stock dividend.</p>"


@pytest.mark.parametrize("said, eps, label", [(SHARES, "1.21", EXPLAINED), (SHARES, "1.24", REVIEW), ("", "1.21", REVIEW)])
def test_a_stock_dividend_lowers_earlier_per_share_figures(said, eps, label):
    now, old = ([line("EarningsPerShareBasic", (P, x), unit="USD/shares", scale=D(1), decimals="2")] for x in (eps, "1.27"))
    assert years(now, old, said)["EarningsPerShareBasic"].label == label


@pytest.mark.parametrize("count, label", [(49_871_000, EXPLAINED), (49_872_000, REVIEW)])
def test_share_counts_whose_data_left_out_the_thousands(count, label):
    now, old = ([line("Shares", (P, x), unit="shares", scale=D(1), decimals=d)] for x, d in ((count, "-3"), (49_871, "0")))
    assert years(now, old)["Shares"].label == label


@pytest.mark.parametrize("dropped, now, label", [(93_037, -232_374, EXPLAINED), (93_037, -232_300, REVIEW), (9, -325_403, REVIEW)])
def test_a_line_that_was_split_is_followed_to_the_dollar(dropped, now, label):
    """The last case ties too, but an amount that small could be a coincidence."""
    a = [dollars("Other", now), dollars("Deferred", -dropped)]
    assert years(a, [dollars("Other", -325_412)])["Other"].label == label


@pytest.mark.parametrize("closing, label", [(917, EXPLAINED), (920, REVIEW)])
def test_closing_cash_follows_an_explained_change_in_cash(closing, label):
    """Opening cash is 100 in both filings, and the change in cash fell by a line that is new this year."""
    end, open_ = at(2024), at(2023)

    def flow(invested, change, cash):
        return [line("Investing", (P, invested)), line(CHANGE, (P, change)), line(CASH, (open_, 100), label="Opening"), line(CASH, (end, cash), label="Closing")]
    rule = {CHANGE: [("Investing", 1), ("Bills", 1)]}
    now = [line("Bills", (P, -20)), *flow(837, 817, closing)]
    found = years(now, flow(837, 837, 937), SAID, rule, kind="cashflow")
    assert found["Closing"].label == label


def test_part_of_a_line_in_a_year_without_a_whole_line_does_not_stop_the_check():
    part = (("srt_LegalEntityAxis", "part"),)
    now, old = ([line("Cash", (at(2024), x), dims=part)] for x in (6, 5))
    assert years(now, old, kind="cashflow")["Cash"].label == REVIEW


def test_a_number_whose_copies_are_all_far_from_the_statement_is_kept():
    """Two companies' filings stopped the program here."""
    near, far = [line(f"Near{i}", (P, i)).cells[0] for i in range(1, 4)], line("Far", (P, 9)).cells[0]
    copy = replace(far, fact_id="copy")
    statement = Statement("income", "x", [P], [line("x", (P, 1)) for _ in range(4)], role="x")
    for row, f in zip(statement.rows, [*near, far]):
        row.cells = [f]
    facts = {(f.concept, f.context): [f] for f in near} | {(far.concept, far.context): [far, copy]}
    places = {f.fact_id: 100 + n for n, f in enumerate(near)} | {far.fact_id: 10, "copy": 9000}
    use_own_copies(statement, facts, places)
    assert [r.cells[0].value for r in statement.rows] == [*(f.value for f in near), far.value]


def test_the_frozen_version_is_the_tagged_one_and_a_change_is_noticed(monkeypatch):
    from phase3 import check5, frozen
    lock = json.loads((check5.HERE / "frozen-v4.json").read_text(encoding="utf-8"))
    assert frozen.digest(frozen.tagged("checks-v4")) == lock["checks-v4"]
    kept = frozen.LOCK
    monkeypatch.setattr(frozen, "tagged", lambda tag: {"auditor/checks.py": b"changed"})
    with pytest.raises(SystemExit, match="isn't the version that was frozen"):
        check5.prepare("checks-v4")
    assert frozen.LOCK == kept
