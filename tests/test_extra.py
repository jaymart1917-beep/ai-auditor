"""The added checks (a draft): each must pass sound numbers, catch a planted error, and admit when it can't be certain."""
from datetime import date
from decimal import Decimal as D

import pytest

from auditor.checks import CANT, PASS, REVIEW, Result, Term
from auditor.checks import Test as Comparison  # a name pytest doesn't mistake for a test
from auditor.xbrl import Context, Fact
from extra import agree, plain, quarters, rank, trends
from extra.printed import printed
from extra.run import TITLES, added_checks
from tests.test_checks import MILLION, at, company, year

SEGMENT = (("us-gaap_StatementBusinessSegmentsAxis", "x_WestMember"),)


def ix(fact_id, text, scale=6):
    return f'<ix:nonfraction id="{fact_id}" scale="{scale}">{text}</ix:nonfraction>'


def note(body, name="us-gaap:DebtDisclosureTextBlock"):
    return f'<ix:nonnumeric id="n" name="{name}">{body}</ix:nonnumeric>'


def filing(statement="100", said=None, table=None, value=100, dims=(), decimals="-6", unit="USD", scale=6):
    """Total assets printed on the balance sheet, and once more in a note's table or in a sentence."""
    report = company().report
    concept, when = "us-gaap_Assets", at(2025)
    on = next(f for f in report.statements[0].rows[1].cells if f.context == when)
    again = Fact(concept, Context(None, when.end, dims), D(value) * MILLION, decimals, unit, "again")
    report.package.facts.setdefault((concept, again.context), []).append(again)
    copy = ix("again", table or said or "100", scale)
    body = f"<table><tr><td>Total assets</td><td>{copy}</td></tr></table>" if table else f"<p>At year end the company had total assets of ${copy} million in all.</p>"
    page = f"<html><body><table><tr><td>Total assets</td><td>{ix(on.fact_id, statement)}</td></tr></table>{note(body)}</body></html>"
    report.package.documents["a.htm"] = page.encode()
    return report


# --- where a number is printed ---
def test_each_number_is_placed_on_a_statement_in_a_note_or_in_a_sentence():
    table, said = (printed(filing(**k)) for k in ({"table": "100"}, {"said": "100"}))
    home = next(p for i, p in table.items() if i != "again")
    assert (home.kind, home.place, home.label) == ("statement", "Balance sheet", "Total assets")
    assert (table["again"].kind, table["again"].place, table["again"].in_table) == ("note", "Debt Disclosure", True)
    assert not said["again"].in_table and said["again"].sentence == "At year end the company had total assets of $100 million in all."


def test_a_note_split_into_linked_pieces_is_still_one_note():
    report = filing(table="100")
    page = report.package.documents["a.htm"].decode()
    page = page.replace('<ix:nonnumeric id="n"', '<ix:nonnumeric id="n" continuedat="c1"').replace(
        "<table><tr><td>Total assets</td><td>" + ix("again", "100"), "</ix:nonnumeric><ix:continuation id='c1'><table><tr><td>Total assets</td><td>"
        + ix("again", "100")).replace("</ix:nonnumeric></body>", "</ix:continuation></body>")
    report.package.documents["a.htm"] = page.encode()
    assert printed(report)["again"].place == "Debt Disclosure"


def test_hidden_numbers_are_ignored():
    report = filing(table="100")
    page = report.package.documents["a.htm"].decode().replace("<ix:nonnumeric", "<ix:header><ix:nonnumeric").replace("</ix:nonnumeric>", "</ix:nonnumeric></ix:header>")
    report.package.documents["a.htm"] = page.encode()
    assert "again" not in printed(report)


# --- check 6 ---
@pytest.mark.parametrize("value, label", [(100, PASS), (101, PASS), (105, REVIEW)])
def test_a_note_must_agree_with_the_statement_within_rounding(value, label):
    assert agree.notes(filing(table=str(value), value=value)).label == label


@pytest.mark.parametrize("other", [{"dims": SEGMENT}, {"unit": "EUR"}])
def test_a_segment_or_another_currency_is_never_compared_with_the_total(other):
    assert agree.notes(filing(table="60", value=60, **other)).tests == []


def test_the_same_digits_with_opposite_signs_in_the_data_are_not_a_flag():
    assert [t.label for t in agree.notes(filing(table="100", value=-100)).tests] == [CANT]
    assert [t.label for t in agree.notes(filing(table="105", value=-105)).tests] == [REVIEW]


# --- check 7 ---
@pytest.mark.parametrize("said, value, label", [("100", 100, PASS), ("110", 110, REVIEW)])
def test_a_tagged_number_in_a_sentence_must_match_the_table(said, value, label):
    result = agree.text(filing(said=said, value=value))
    assert result.label == label and "total assets of $" in result.tests[0].printed.label


def test_the_word_a_reader_sees_counts_more_than_the_tag():
    """The tag says 100 thousand, but the sentence says 100 million, which is what the balance sheet shows."""
    assert agree.text(filing(said="100", value=D("0.1"), decimals="-3", scale=3)).label == PASS
    wrong = filing(said="100")
    wrong.package.documents["a.htm"] = wrong.package.documents["a.htm"].replace(b" million", b" billion")
    assert agree.text(wrong).label == REVIEW


def test_a_sentence_number_that_no_table_shows_cannot_be_checked():
    assert [t.label for t in agree.text(filing(said="60", value=60, dims=SEGMENT)).tests] == [CANT]


# --- check 8 ---
def text(*said, **change):
    a = company(document="".join(f"<p>{s}</p>" for s in said), **change)
    a.report.cover["DocumentFiscalYearFocus"] = "2025"
    for st in a.report.statements:
        for row in st.rows:
            row.label = {"Costs": "Operating expenses", "ProfitLoss": "Net income (loss)", "Assets": "Total assets"}.get(row.label, row.label)
    return plain.sentences(a.report)


@pytest.mark.parametrize("said, labels", [
    ("Operating expenses were $50 million for the year ended December 31, 2025.", [PASS]),
    ("Operating expenses were $55 million for the year ended December 31, 2025.", [REVIEW]),
    ("Our operating expenses increased by $2 million to $50 million in 2025 from $50 million in 2024.", [PASS, PASS]),
    ("Our operating expenses increased by $2 million to $50 million in 2025 from $58 million in 2024.", [PASS, REVIEW]),
    ("Net loss was $40 million and $47 million for the years ended December 31, 2025 and 2024, respectively.", [PASS, REVIEW]),
    ("Operating expenses were $55 million, which management considers reasonable.", [CANT]),
    ("Operating expenses were $55 million for the year ended December 31, 2019.", [CANT]),
    ("Operating expenses were $20 million for the year ended December 31, 2025 in our West segment.", [CANT]),
    ("We believe that operating expenses may exceed $55 million in 2026.", []),
])
def test_a_plain_sentence_is_compared_only_when_code_can_read_all_of_it(said, labels):
    assert [t.label for t in text(said).tests] == labels


def test_the_sentence_is_quoted_word_for_word_with_a_link():
    said = "Operating expenses were $55 million for the year ended December 31, 2025."
    quote = text(said).tests[0].evidence[0]
    assert quote.text == said and quote.url.startswith("https://") and "#:~:text=" in quote.url


@pytest.mark.parametrize("amount, value, slack", [("$31.5 million", "31500000", "50000"), ("$3,952,000", "3952000", "500"), ("$3,952,289", "3952289", "0.5"),
                                                  ("$1.25 billion", "1250000000", "5000000")])
def test_an_amount_can_be_off_by_half_its_last_printed_digit(amount, value, slack):
    assert plain.printed_amount(amount) == (D(value), D(slack))


def test_digits_cut_off_instead_of_rounded_are_not_a_flag():
    test = text("Operating expenses were $49.9 million for the year ended December 31, 2025.", Costs=D("49.98")).tests[0]
    assert test.label == PASS
    a = text("Operating expenses were $31.5 million for the year ended December 31, 2025.", Costs=D("32.4")).tests[0]
    assert a.label == REVIEW


def test_two_amounts_for_one_name_and_year_may_be_about_different_things():
    year_end = "million for the year ended December 31, 2025."
    result = text(f"Operating expenses were $50 {year_end}", f"Operating expenses were $20 {year_end}")
    assert sorted(t.label for t in result.tests) == sorted([PASS, CANT])


def test_a_sentence_that_counts_the_next_line_too_is_not_a_flag():
    """Costs of 50 and the line printed below it, 40, make 90. No neighbour makes 95."""
    end = "million for the year ended December 31, 2025."
    assert [t.label for t in text(f"Operating expenses were $140 {end}").tests] == [CANT]  # 50 + the 90 above it
    assert [t.label for t in text(f"Operating expenses were $145 {end}").tests] == [REVIEW]


# --- check 9 ---
def quarter(n):
    ends = [date(2025, 3, 31), date(2025, 6, 30), date(2025, 9, 30), date(2025, 12, 31)]
    return Context(date(2025, 3 * n - 2, 1), ends[n - 1])


def by_quarter(*amounts):
    return company(extra=[("Revenues", quarter(n), v) for n, v in enumerate(amounts, 1) if v is not None]).report


@pytest.mark.parametrize("amounts, label", [((20, 20, 20, 30), PASS), ((20, 20, 20, 40), REVIEW), ((20, 20, 20, None), CANT), ((), CANT)])
def test_four_stated_quarters_must_add_up_and_a_missing_one_is_never_worked_out(amounts, label):
    assert quarters.quarterly(by_quarter(*amounts)).label == label


# --- check 10 ---
def two_years(new, old, **change):
    """Costs of `new` million this year and `old` last year, on revenue of 90 million."""
    a = company(Costs=new, **change)
    row = next(r for r in a.report.statements[1].rows if r.label == "Costs")
    row.cells[1] = None if old is None else Fact(row.concept, year(2024), D(old) * MILLION, "-6", "USD", "old")
    return next(t for t in trends.trends(a.report).tests if t.name == "Income statement: Costs")


@pytest.mark.parametrize("new, old, label", [(50, 30, trends.LOOK), (50, 40, trends.USUAL), (3, 1, trends.USUAL), (50, 0, trends.LOOK), (50, None, CANT)])
def test_a_change_is_worth_a_look_only_if_large_in_both_ways(new, old, label):
    assert two_years(new, old).label == label


def test_a_trend_is_never_called_an_inconsistency():
    report = company(Costs=500).report
    result = trends.trends(report)
    assert {t.label for t in result.tests} <= {trends.LOOK, trends.USUAL, CANT}
    assert rank.rank(report, [result]) == []


def test_without_revenue_the_change_is_measured_against_total_assets():
    assert "of total assets" in two_years(50, 10, Revenues=0).note


# --- ranking ---
def flag(name, difference, *parts, printed=50, unit="USD", note="Doesn't match"):
    facts = [Fact("us-gaap_X", year(2025), D(v) * MILLION, "-6", unit, None) for v in (printed, *parts)]
    return Comparison(name, REVIEW, note, year(2025), Term("X", facts[0]), [Term("Y", f) for f in facts[1:]], D(str(difference)) * MILLION)


def test_flags_are_ordered_by_size_and_confidence_with_a_reason():
    small, large = flag("Income statement: A", "0.05"), flag("Income statement: B", 9)
    known = {2: rank.Record(9, 10, 5, rank.Fraction(4, 5))}
    found = rank.rank(company().report, [Result(2, REVIEW, "", [small, large])], known)
    assert [(x.place, x.test) for x in found] == [(1, large), (2, small)]
    assert "9M is 10% of revenue" in found[0].reason and "9 of 10 flags from this check were real" in found[0].reason


def test_a_check_with_no_track_record_gets_medium_confidence():
    found = rank.rank(company().report, [Result(8, REVIEW, "", [flag("Text: a", 9)])], {})
    assert found[0].confidence == 2 and "no track record" in found[0].reason


def test_a_difference_of_twice_a_part_lowers_confidence():
    known = {2: rank.Record(9, 10, 5, rank.Fraction(4, 5))}
    result = Result(2, REVIEW, "", [flag("Income statement: A", 10, 5), flag("Income statement: B", 10, 6)])
    assert [x.confidence for x in rank.rank(company().report, [result], known)] == [3, 2]


def test_net_income_and_share_counts_are_measured_against_the_right_thing():
    report = company().report
    assert rank.measured(report, 3, flag("Net income", 4)) == (D("0.1"), "net income")
    assert rank.measured(report, 5, flag("Income statement: Shares", 5, unit="shares")) == (D("0.1"), "the number itself")
    assert rank.measured(report, 1, flag("Total assets", 4)) == (D("0.04"), "total assets")


def test_ranking_never_changes_a_label_and_leaves_out_everything_but_needs_review():
    tests = [flag("Income statement: A", 1), Comparison("B", PASS), Comparison("C", CANT)]
    assert len(rank.rank(company().report, [Result(2, REVIEW, "", tests)], {})) == 1
    assert [t.label for t in tests] == [REVIEW, PASS, CANT]


def test_the_track_record_counts_each_filing_once(tmp_path):
    path = tmp_path / "judged.csv"
    rows = ["check,company,label", *["5,Big,real"] * 9, "5,Small,our mistake", "5,Other,can't tell"]
    path.write_text("\n".join(rows), encoding="utf-8")
    assert rank.record(path)[5] == rank.Record(9, 11, 3, rank.Fraction(2, 5))


def test_all_added_checks_run_on_one_filing():
    report = company().report
    assert [r.number for r in added_checks(report)] == list(TITLES)
