"""Offline tests on a small made-up filing. No network and no real company data."""
from datetime import date
from decimal import Decimal

import pytest

from auditor import xbrl
from auditor.edgar import Edgar, EdgarError, Filing, load_contact, save_contact
from auditor.render import number, page
from auditor.statements import Report, build, fact_positions, pick_roles, use_own_copies
from auditor.verify import compare

NS = ('xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:link="http://www.xbrl.org/2003/linkbase" '
      'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:us-gaap="http://fasb.org/us-gaap/2025" '
      'xmlns:xbrldi="http://xbrl.org/2006/xbrldi" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"')
LABEL = "http://www.xbrl.org/2003/role/"
NEGATED = "http://www.xbrl.org/2009/role/negatedLabel"


def ctx(cid, end, start=None, member=None):
    period = (f"<xbrli:startDate>{start}</xbrli:startDate><xbrli:endDate>{end}</xbrli:endDate>" if start
              else f"<xbrli:instant>{end}</xbrli:instant>")
    seg = (f'<xbrli:segment><xbrldi:explicitMember dimension="us-gaap:PartAxis">us-gaap:{member}'
           "</xbrldi:explicitMember></xbrli:segment>") if member else ""
    return (f'<xbrli:context id="{cid}"><xbrli:entity><xbrli:identifier scheme="x">1</xbrli:identifier>{seg}'
            f"</xbrli:entity><xbrli:period>{period}</xbrli:period></xbrli:context>")


def fact(tag, c, value, fid, decimals="-6", nil=False):
    extra = 'xsi:nil="true"' if nil else f'decimals="{decimals}"'
    return f'<us-gaap:{tag} contextRef="{c}" unitRef="usd" id="{fid}" {extra}>{value}</us-gaap:{tag}>'


INSTANCE = f"""<xbrli:xbrl {NS}>
{ctx('y25', '2025-12-31', '2025-01-01')}{ctx('y24', '2024-12-31', '2024-01-01')}
{ctx('q4', '2025-12-31', '2025-10-01')}
{ctx('i25', '2025-12-31')}{ctx('i24', '2024-12-31')}{ctx('i23', '2023-12-31')}
{ctx('y25a', '2025-12-31', '2025-01-01', 'AMember')}{ctx('y25z', '2025-12-31', '2025-01-01', 'NoteOnlyMember')}
<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
{fact('NetIncomeLoss', 'y25', 90000000, 'f1')}{fact('NetIncomeLoss', 'y24', 80000000, 'f2')}
{fact('NetIncomeLoss', 'y25', 90100000, 'f3', '-5')}{fact('NetIncomeLoss', 'q4', 5000000, 'f4')}
{fact('NetIncomeLoss', 'y25a', 60000000, 'f5')}{fact('NetIncomeLoss', 'y25z', 1000000, 'f6')}
{fact('NetCashProvidedByUsedInOperatingActivities', 'y25', 70000000, 'f7')}
{fact('NetCashProvidedByUsedInOperatingActivities', 'y24', 60000000, 'f8')}
{fact('Dividends', 'y25', 20000000, 'f9')}{fact('Dividends', 'y24', '', 'f10', nil=True)}
{fact('Cash', 'i25', 50000000, 'f11')}{fact('Cash', 'i24', 40000000, 'f12')}{fact('Cash', 'i23', 30000000, 'f13')}
</xbrli:xbrl>""".encode()

ROLE = "http://x/role/cf"
LINES = [("StatementAbstract", None), ("PartAxis", None), ("AMember", None),
         ("NetIncomeLoss", LABEL + "label"), ("NetCashProvidedByUsedInOperatingActivities", LABEL + "label"),
         ("Dividends", NEGATED), ("Cash", LABEL + "periodStartLabel"), ("Cash", LABEL + "periodEndLabel")]


def presentation():
    # Locators are listed backwards to prove that "order" decides the layout.
    locs = "".join(f'<link:loc xlink:type="locator" xlink:label="L{i}" xlink:href="s.xsd#us-gaap_{c}"/>'
                   for i, (c, _) in enumerate(LINES))
    arcs = "".join(f'<link:presentationArc xlink:from="L0" xlink:to="L{i}" order="{i}" '
                   + (f'preferredLabel="{p}"' if p else "") + "/>"
                   for i, (_, p) in reversed(list(enumerate(LINES))) if i)
    return (f'<link:linkbase {NS}><link:presentationLink xlink:role="{ROLE}">{locs}{arcs}'
            "</link:presentationLink></link:linkbase>").encode()


@pytest.fixture
def cashflow():
    roles = {ROLE: xbrl.Role(ROLE, "0000005 - Statement - CASH FLOWS")}
    xbrl.parse_presentation(presentation(), roles)
    facts, _ = xbrl.parse_instance(INSTANCE)
    return build("cashflow", pick_roles(roles)["cashflow"], facts, {})


def row(st, concept, nth=0):
    return [r for r in st.rows if r.concept == "us-gaap_" + concept][nth]


def test_only_full_year_columns_newest_first(cashflow):
    assert [c.end for c in cashflow.columns] == [date(2025, 12, 31), date(2024, 12, 31)]


def test_company_order_is_kept(cashflow):
    assert [r.concept for r in cashflow.rows if ":" not in r.label] == [
        "us-gaap_NetIncomeLoss", "us-gaap_NetCashProvidedByUsedInOperatingActivities",
        "us-gaap_Dividends", "us-gaap_Cash", "us-gaap_Cash"]


def test_most_precise_duplicate_wins(cashflow):
    assert row(cashflow, "NetIncomeLoss").cells[0].fact_id == "f3"


def test_opening_and_closing_cash(cashflow):
    assert [f.fact_id for f in row(cashflow, "Cash", 0).cells] == ["f12", "f13"]
    assert [f.fact_id for f in row(cashflow, "Cash", 1).cells] == ["f11", "f12"]


def test_negated_label_flips_display_not_source(cashflow):
    r = row(cashflow, "Dividends")
    assert (r.cells[0].value, r.shown(0)) == (Decimal(20000000), Decimal(-20000000))


def test_missing_number_stays_missing(cashflow):
    assert row(cashflow, "Dividends").cells[1] is None


def test_only_breakdowns_on_the_statement_are_shown(cashflow):
    splits = [r.cells[0].fact_id for r in cashflow.rows if ":" in r.label]
    assert splits == ["f5"]


def test_every_number_links_to_its_spot_in_the_filing(cashflow):
    f = Filing("X", "X <Co>", 1, "0000000001-25-000001", "10-K", "2026-02-01", "2025-12-31", "x.htm")
    html = page(Report(f, {}, [cashflow]))
    for r in cashflow.rows:
        for c in filter(None, r.cells):
            assert f'href="{f.doc_url}#{c.fact_id}"' in html
    assert "X &lt;Co&gt;" in html and "Couldn't find: Balance sheet, Income statement" in html


def test_numbers_are_never_rounded():
    assert number(Decimal("-1234500000"), "USD", 6) == "(1,234.5)"
    assert number(Decimal("100000000"), "USD", 6) == "100"
    assert number(Decimal("2.5"), "USD/shares", 6) == "2.50"
    assert number(Decimal("0.125"), "USD/shares", 6) == "0.125"


class Web:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return type("R", (), {"status_code": self.status, "content": b"body"})()


def test_cache_hit_and_damaged_cache(tmp_path):
    web = Web()
    e = Edgar("t@test.invalid", tmp_path, web)
    url = "https://www.sec.gov/a.xml"
    assert e.get(url) == e.get(url) == b"body" and len(web.calls) == 1
    next(e.files.iterdir()).write_bytes(b"damaged")
    assert e.get(url) == b"body" and len(web.calls) == 2


def test_only_sec_hosts_and_no_redirects(tmp_path):
    web = Web()
    e = Edgar("t@test.invalid", tmp_path, web)
    for bad in ("https://example.com/a", "http://www.sec.gov/a", "https://www.sec.gov.evil.com/a"):
        with pytest.raises(EdgarError):
            e.get(bad)
    assert not web.calls
    e.get("https://data.sec.gov/a")
    assert web.calls[0][1]["allow_redirects"] is False


def test_refusal_stops_at_once_and_is_not_cached(tmp_path):
    web = Web(429)
    e = Edgar("t@test.invalid", tmp_path, web)
    with pytest.raises(EdgarError, match="Wait 10 minutes"):
        e.get("https://www.sec.gov/a")
    assert len(web.calls) == 1 and not list(e.files.iterdir())


def test_blank_contact_is_refused(tmp_path):
    p = tmp_path / "c.json"
    p.write_text('{"contact_email": ""}')
    with pytest.raises(EdgarError):
        load_contact(p)


def sec_page(net_income="$ 90.1"):
    def tr(tag, *cells):
        tds = "".join(f'<td class="{"nump" if c else "text"}">{c}<span></span></td>' for c in cells)
        return f"""<tr><td class="pl"><a onclick="top.Show.showAR( this, 'defref_us-gaap_{tag}', window );">x</a></td>{tds}</tr>"""
    return ("""<html><table class="report"><tr><th>CASH FLOWS - USD ($)<br> $ in Millions</th></tr>"""
            + tr("NetIncomeLoss", net_income, "$ 80") + tr("NetIncomeLoss", "60", "")
            + tr("NetCashProvidedByUsedInOperatingActivities", "70", "60") + tr("Dividends", "(20)", "")
            + tr("Cash", "40", "30") + tr("Cash", "$ 50", "$ 40") + "</table></html>").encode()


def test_comparison_with_sec_page_matches(cashflow):
    assert compare(cashflow, sec_page()) == (10, [])


def test_comparison_reports_a_difference(cashflow):
    matched, problems = compare(cashflow, sec_page("$ 91.0"))
    assert matched == 9 and len(problems) == 2


def test_comparison_refuses_a_page_without_a_statement(cashflow):
    with pytest.raises(ValueError):
        compare(cashflow, b"<html><p>moved</p></html>")


def test_typed_contact_is_saved_and_bad_input_refused(tmp_path):
    p = tmp_path / "c.json"
    assert not save_contact("not an email", p) and not p.exists()
    assert save_contact(" t@test.invalid ", p) and load_contact(p) == "t@test.invalid"


def test_repeated_number_uses_the_copy_on_this_statement(cashflow):
    # f1 is printed on the income statement, f3 on the cash flow statement beside f7 and f8.
    ids = ["f1", "f2"] + ["pad"] * 20 + ["f3", "f7", "f8", "f9", "f12", "f13", "f11"]
    doc = "<html>" + "".join(f'<ix:nonFraction id="{i}">1</ix:nonFraction>' if i != "pad" else "<p>x</p>"
                             for i in ids) + "</html>"
    facts, _ = xbrl.parse_instance(INSTANCE.replace(b'"f3" decimals="-5"', b'"f3" decimals="-6"'))
    st = cashflow
    assert facts[(st.rows[0].concept, st.columns[0])][0].fact_id == "f1"
    use_own_copies(st, facts, fact_positions(doc.encode()))
    assert row(st, "NetIncomeLoss").cells[0].fact_id == "f3"
    assert row(st, "Cash", 1).cells[0].fact_id == "f11"


def test_closing_balance_links_to_its_own_row(cashflow):
    # 2024's balance is printed twice: as 2025's opening (f12) and as 2024's closing (f12b).
    extra = fact("Cash", "i24", 40000000, "f12b").encode()
    facts, _ = xbrl.parse_instance(INSTANCE.replace(b"</xbrli:xbrl>", extra + b"</xbrli:xbrl>"))
    doc = "".join(f'<ix:nonFraction id="{i}">1</ix:nonFraction>' for i in ("f7", "f8", "f12", "f13", "f11", "f12b"))
    use_own_copies(cashflow, facts, fact_positions(f"<html>{doc}</html>".encode()))
    assert [f.fact_id for f in row(cashflow, "Cash", 1).cells] == ["f11", "f12b"]
