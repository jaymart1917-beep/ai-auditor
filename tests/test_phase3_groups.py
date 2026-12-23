"""Grouping real corrections from the original and corrected numbers alone."""
from phase3.groups import CANT, OUTSIDE, WITHIN, group
from tests.test_checks import company

BOTH = "LiabilitiesAndStockholdersEquity"


def test_an_error_carried_through_every_line_is_outside():
    assert group(company(Assets=120, StockholdersEquity=55, **{BOTH: 120}).report, company().report)[0] == OUTSIDE


def test_a_correction_to_only_one_side_is_within():
    assert group(company(Assets=120).report, company().report)[0] == WITHIN


def test_nothing_changed_on_the_statements_cant_be_grouped():
    assert group(company().report, company().report)[0] == CANT
