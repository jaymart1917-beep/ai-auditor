"""The company selection, run on a made-up SEC."""
import csv
import io
import json
import zipfile
from types import SimpleNamespace as NS

import pytest

from auditor.edgar import EdgarError
from phase3 import choose, filing_list
from phase3.choose import Row, corrected_later, fill_groups, key_changes, not_eligible, split

KEYS = ("form", "accessionNumber", "filingDate", "reportDate", "items", "isInlineXBRL")


def rows(*extra):
    base = [("10-K", "B", "2025-02-20", "2024-12-31", "", 1), ("10-K", "A", "2024-02-20", "2023-12-31", "", 1),
            ("10-K", "Z", "2023-02-20", "2022-12-31", "", 1)]
    return sorted([*base, *extra], key=lambda r: r[2], reverse=True)


def record(rows_, sic="2834", category="Large accelerated filer", kind="operating", name="Co", files=()):
    return {"name": name, "tickers": ["T"], "sic": sic, "sicDescription": "x", "category": category, "entityType": kind,
            "filings": {"recent": {k: [r[i] for r in rows_] for i, k in enumerate(KEYS)}, "files": list(files)}}


def listing(tmp_path, records):
    path = tmp_path / "list.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in records.items():
            z.writestr(name if isinstance(name, str) else f"CIK{name:010d}.json", json.dumps(body))
    return path


def numbers(later_income=100_000_000, later_form="10-K", accn="B", filed="2025-02-20", assets=900_000_000):
    year = {"start": "2023-01-01", "end": "2023-12-31"}
    return {"facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [{**year, "val": 100_000_000, "accn": "A", "form": "10-K", "filed": "2024-02-20"},
                                            {**year, "val": later_income, "accn": accn, "form": later_form, "filed": filed}]}},
        "Assets": {"units": {"USD": [{"end": "2023-12-31", "val": assets, "accn": "A", "form": "10-K", "filed": "2024-02-20"}]}}}}}


def company(tmp_path, rec):
    return choose.FilingList(listing(tmp_path, {1: rec})).company(1)


@pytest.mark.parametrize("rec, reason", [
    (record(rows()), ""),
    (record(rows(), sic="6770"), "not an operating"),
    (record(rows(), kind="other"), "not an operating"),
    (record(rows(), category=""), "no size"),
    (record(rows()[:1] + rows()[2:]), "2024 window"),
    (record(rows()[:2]), "year before"),
    (record([(*r[:5], 0) for r in rows()]), "2024 window")])
def test_eligibility(tmp_path, rec, reason):
    assert not_eligible(company(tmp_path, rec)).startswith(reason) if not reason else reason in not_eligible(company(tmp_path, rec))


def test_older_filings_kept_in_a_second_file_are_found(tmp_path):
    main = record(rows()[:1], files=[{"name": "CIK0000000001-submissions-001.json", "filingTo": "2024-06-01"}])
    old = record(rows()[1:])["filings"]["recent"]
    c = choose.FilingList(listing(tmp_path, {1: main, "CIK0000000001-submissions-001.json": old})).company(1)
    assert not_eligible(c) == "" and choose.chosen_10k(c).accession == "A"
    assert "missing" in not_eligible(company(tmp_path, main))  # never silently treated as "no 10-K"


def test_no_known_corrections_rule(tmp_path):
    c = company(tmp_path, record(rows()))
    assert corrected_later(c, lambda _: numbers()) == ""
    assert "differently" in corrected_later(c, lambda _: numbers(later_income=93_000_000))
    assert "differently" in corrected_later(c, lambda _: numbers(93_000_000, "10-Q", "Q", "2024-08-01"))
    assert "no number summary" in corrected_later(c, lambda _: None)
    noticed = company(tmp_path, record(rows(("8-K", "N", "2024-09-01", "2024-08-30", "4.02,9.01", 0))))
    assert "4.02" in corrected_later(noticed, lambda _: numbers())
    earlier = company(tmp_path, record(rows(("8-K", "N", "2023-09-01", "2023-08-30", "4.02", 0))))
    assert corrected_later(earlier, lambda _: numbers()) == ""


def test_rounding_is_not_a_correction_but_a_small_real_change_is():
    original = Row("10-K", "A", "2024-02-20", "2023-12-31", [], True)
    f = numbers(later_income=100_400_000)  # the original rounds to millions
    f["facts"]["us-gaap"]["Assets"]["units"]["USD"].append(
        {"end": "2024-12-31", "val": 950_123_456, "accn": "B", "form": "10-K", "filed": "2025-02-20"})
    assert key_changes(f, original)[1] == []
    f["facts"]["us-gaap"]["Assets"]["units"]["USD"][0]["val"] = 900_000_123  # now it reports exact dollars
    assert len(key_changes(f, original)[1]) == 1


def test_a_number_that_is_not_a_whole_dollar_is_read_and_compared():
    original = Row("10-K", "A", "2024-02-20", "2023-12-31", [], True)
    assets = {"end": "2023-12-31", "form": "10-K"}

    def summary(was, now, *more):
        entries = [{**assets, "val": was, "accn": "A", "filed": "2024-02-20"}, {**assets, "val": now, "accn": "B", "filed": "2025-02-20"}, *more]
        return {"facts": {"us-gaap": {"Assets": {"units": {"USD": entries}}}}}
    assert choose.rounding(summary(1234.56, -21.345)) == {"A": 1, "B": 1}
    assert key_changes(summary(1234.56, 1235), original) == ({"total assets"}, [])  # the same amount, printed to the dollar
    assert len(key_changes(summary(1234.56, 1334.56), original)[1]) == 1
    old = {"end": "2000-12-31", "val": -21.345, "accn": "OLD", "form": "10-K", "filed": "2012-01-31"}  # how it was found
    assert choose.rounding(summary(5_000_000, 5_000_000, old)) == {"A": 10 ** 6, "B": 10 ** 6, "OLD": 1}
    assert key_changes(summary(5_000_000, 5_000_000, old), original)[1] == []


def test_short_groups_are_filled_by_rule_and_never_twice():
    def co(n, sic, size):
        return NS(cik=n, name=str(n), industry="Health" if sic == 2834 else "Utilities", size=size)
    people = [co(n, 2834, "Large") for n in range(2)] + [co(n, 2834, "Accelerated") for n in range(10, 17)]
    people += [co(n, 2834, "Small") for n in range(20, 24)] + [co(30, 4911, "Small")]
    groups, notes = fill_groups(people, lambda c: c.cik != 11)
    ids = {k: [c.cik for c in v] for k, v in groups.items()}
    assert ids["Health", "Accelerated"] == [10, 12, 13, 14, 15]
    assert ids["Health", "Large"] == [0, 1, 16]  # the one Accelerated company left over; Small has none to spare
    assert ids["Health", "Small"] == [20, 21, 22, 23]
    everyone = [c for v in ids.values() for c in v]
    assert len(everyone) == len(set(everyone)) and 11 not in everyone
    assert [ids["Utilities", s] for s in choose.SIZES] == [[], [], [30]]
    assert any("ran out" in n for n in notes)


def test_split_keeps_held_out_places_when_a_group_is_short():
    assert [s for s, _ in split(list("abcde"))] == ["tuning"] * 2 + ["held-out"] * 3
    assert [s for s, _ in split(list("abcd"))] == ["tuning"] + ["held-out"] * 3
    assert [s for s, _ in split(list("ab"))] == ["held-out"] * 2


def test_whole_selection_from_zip_to_files(tmp_path, monkeypatch):
    notice = ("8-K", "N", "2024-09-01", "2024-08-30", "4.02", 0)
    fixed = ("10-K/A", "A2", "2024-10-01", "2023-12-31", "", 1)
    records = {n: record(rows(), name=f"Co {n}") for n in range(1, 9)} | {50: record(rows(notice, fixed), name="Fixed Co")}
    path = listing(tmp_path, records)
    monkeypatch.setattr(choose, "HERE", tmp_path)
    (tmp_path / "excluded.csv").write_text("cik,ticker,why\n3,X,Phase 2\n")
    (tmp_path / "draw_order.csv").write_text("draw,cik,ticker,company\n" + "".join(f"{i},{n},T,x\n" for i, n in enumerate((50, 3, 8, 1, 2, 4, 5, 6, 7), 1)))

    class Sec:
        def json(self, url):
            cik = int(url[-15:-5])
            if cik == 1:
                raise EdgarError("The SEC returned 404 for x")
            return numbers(80_000_000, "10-K/A", "A2", "2024-10-01") if cik == 50 else numbers()
    choose.run(Sec(), path, lambda *_: None)
    picked = list(csv.DictReader(io.StringIO((tmp_path / "companies.csv").read_text())))
    assert [int(r["cik"]) for r in picked] == [8, 2, 4, 5, 6, 7]  # 50 was corrected, 3 is excluded, 1 can't be compared
    assert [r["set"] for r in picked] == ["tuning"] * 2 + ["held-out"] * 4
    assert (picked[5]["size"], picked[5]["filled_group"]) == ("Large", "Accelerated")  # a top-up keeps its real size
    fixed_rows = list(csv.DictReader(io.StringIO((tmp_path / "corrected.csv").read_text())))
    assert [r["company"] for r in fixed_rows] == ["Fixed Co"] and "80,000,000" in fixed_rows[0]["what_changed"]


class Response:
    def __init__(self, body, status=200, size=None):
        self.body, self.status_code, self.headers = body, status, {"Content-Length": str(size or len(body))}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def iter_content(self, n):
        yield from (self.body[i:i + n] for i in range(0, len(self.body), n))


@pytest.fixture
def sec(monkeypatch):
    monkeypatch.setattr(filing_list, "load_contact", lambda: "test@example.com")
    return lambda response: NS(get=lambda *a, **k: response)


def test_download_stops_before_reading_when_space_is_short(tmp_path, sec):
    response = Response(b"x", size=1_500_000_000)
    response.iter_content = lambda n: pytest.fail("must not download")
    with pytest.raises(filing_list.NotEnoughSpace):
        filing_list.download(tmp_path / "s.zip", lambda *_: None, sec(response), free=lambda: 90 * filing_list.GB)
    assert not list(tmp_path.iterdir())


def test_incomplete_download_is_never_kept(tmp_path, sec):
    body = listing(tmp_path, {1: record(rows())}).read_bytes()
    target, plenty = tmp_path / "s.zip", lambda: 900 * filing_list.GB
    with pytest.raises(EdgarError):
        filing_list.download(target, lambda *_: None, sec(Response(body[:-30], size=len(body))), plenty)
    assert not target.exists() and not target.with_suffix(".part").exists()
    filing_list.download(target, lambda *_: None, sec(Response(body)), plenty)
    assert target.read_bytes() == body and filing_list.unzipped_size(target) == 4096


@pytest.mark.parametrize("notice_filed, counts", [("2024-02-19", False), ("2024-02-20", False), ("2024-02-21", True)])
def test_a_notice_counts_only_if_filed_after_the_10k(tmp_path, notice_filed, counts):
    """The 10-K here was filed 2024-02-20: the day before, the same day, the day after. Both sets use the same rule."""
    path = listing(tmp_path, {1: record(rows(("8-K", "N", notice_filed, notice_filed, "4.02", 0)))})
    source = choose.FilingList(path)
    assert ("4.02" in corrected_later(source.company(1), lambda _: numbers())) == counts
    # Real corrections: the changed 10-K qualifies only if the notice came after it.
    found = choose.find_corrected(source, [1], lambda _: numbers(80_000_000), lambda *_: None)
    assert [k.accession for _, k, _, _ in found] == (["A"] if counts else [])
