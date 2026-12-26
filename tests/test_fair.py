"""The fair test's program: locked before the go-ahead, nothing overwritten, and the owner's check next to every score."""
import csv
import json
from dataclasses import replace

import pytest

from phase3 import fair, fair_files, fair_judge, fair_score, filings, heldout
from phase3.heldout_score import Resampler, Share, flag_id
from phase3.plant import CANT, CAUGHT, MISSED

ALL, FIRST, FIVE = fair.GROUPS


def flag(check, line, printed="100", difference="5"):
    return {"check": check, "label": "Needs review", "summary": "1 of 2 comparisons match",
            "tests": [{"name": line, "label": "Needs review", "note": "", "period": "2023-12-31", "printed": printed, "difference": difference, "parts": [["x", "95"]]}]}


def row(a, *results, **more):
    return {"company": a, "accession": a, "results": list(results), "plants": [], "extra": []} | more


def ident(a, check, line):
    return flag_id({"accession": a, "check": check, "line": line, "period": "2023-12-31", "printed": "100", "difference": "5"})


# --- nothing opens or starts too early ---
@pytest.fixture
def place(tmp_path, monkeypatch):
    p = fair.Place("fair test", tmp_path / "filings.json", tmp_path / "list.csv", tmp_path / "out", tmp_path)
    monkeypatch.setattr(fair, "FAIR", p)
    p.list.write_text("accession,prior_accession\nA,B\n", encoding="utf-8")
    return p


def entries(*accessions, problem=""):
    return [{"accession": a, "company": "C", "role": "10-K", "problem": problem} for a in accessions]


def test_no_filing_opens_before_the_go_ahead(place):
    with pytest.raises(SystemExit, match="hasn't approved"):
        fair_files.FairOnly()
    heldout.save(place.file("approved.json"), {"approved": True})
    heldout.save(place.manifest, entries("0000000001-24-000001"))
    reader = fair_files.FairOnly()
    with pytest.raises(SystemExit, match="isn't in the fair test"):
        reader.get("https://www.sec.gov/Archives/edgar/data/1/000000000224000002/x.htm")


def test_the_run_can_only_be_approved_with_exactly_the_listed_filings(place):
    assert fair.not_ready(place) == ["the filings aren't downloaded yet"]
    heldout.save(place.manifest, entries("A"))
    assert "aren't exactly" in fair.not_ready(place)[0]
    heldout.save(place.manifest, entries("A", "B", problem="SEC server error after 3 tries"))
    assert "temporary SEC error" in fair.not_ready(place)[0]
    heldout.save(place.manifest, entries("A", "B", problem="no data files"))  # stays in the total as a filing that couldn't be read
    assert fair.not_ready(place) == []


def test_the_run_stops_if_anything_changed_since_the_go_ahead(place, monkeypatch):
    monkeypatch.setattr(heldout, "git", lambda *a: "")
    with pytest.raises(SystemExit, match="isn't there"):
        fair.unchanged(place)
    now = {"phase3/fair.py": "1", "checks-v4": "2"}
    heldout.save(place.file("approved.json"), {"fingerprints": now})
    monkeypatch.setattr(fair, "fingerprints", lambda names=None: dict(now))
    fair.unchanged(place)
    monkeypatch.setattr(fair, "fingerprints", lambda names=None: now | {"checks-v4": "3"})
    with pytest.raises(SystemExit, match="changed since the go-ahead: checks-v4"):
        fair.unchanged(place)


def test_every_program_and_list_is_in_the_fingerprint():
    found = fair.fingerprints()
    assert {"phase3/fair.py", "phase3/fair_score.py", "phase3/fair_judge.py", "phase3/plant.py", "phase3/fair-companies.csv", "phase3/judge-brief.md", "checks-v3", "checks-v4"} <= found.keys()


def test_the_download_never_touches_the_first_tests_list(monkeypatch, tmp_path):
    seen, before = [], filings.MANIFEST
    monkeypatch.setattr(fair_files, "LOG", tmp_path / "log.txt")
    monkeypatch.setattr(heldout, "git", lambda *a: "")
    for name in ("FilingList", "wanted", "Edgar"):
        monkeypatch.setattr(fair_files, name, lambda *a: [])
    monkeypatch.setattr(fair_files, "load_contact", lambda: "")

    def broken(*_):
        seen.append(filings.MANIFEST)
        raise ValueError("a crash for someone@example.com")
    monkeypatch.setattr(filings, "run", broken)
    assert fair_files.main() == 1 and seen == [fair.FAIR.manifest] and filings.MANIFEST == before != fair.FAIR.manifest
    text = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert "ValueError: a crash for [email]" in text and "example.com" not in text


def test_uncommitted_changes_stop_the_download(monkeypatch, tmp_path):
    monkeypatch.setattr(fair_files, "LOG", tmp_path / "log.txt")
    monkeypatch.setattr(heldout, "git", lambda *a: " M phase3/fair.py")
    monkeypatch.setattr(filings, "run", lambda *a: pytest.fail("it started"))
    assert fair_files.main() == 1


# --- the owner's flags ---
PICKED = [{"id": i, "company": "C", "line": "L", "period": "P"} for i in "abc"]
JUDGES = {i: {"label": "our mistake", "reason": "r"} for i in "abc"}


def test_both_labels_are_saved_and_any_difference_is_a_disagreement():
    done = fair_judge.owners_rows(PICKED, JUDGES, ["1 = our mistake", "2=real: no note anywhere", "3 = can’t tell"])
    assert [(r["owner_label"], r["judges_label"], r["disagreed"]) for r in done] == [("our mistake", "our mistake", "no"), ("real", "our mistake", "yes"), ("can't tell", "our mistake", "yes")]
    assert done[1]["owner_reason"] == "no note anywhere"


@pytest.mark.parametrize("words", [["1 = real"], ["1 = real", "1 = real", "2 = real"], ["1 = maybe", "2 = real", "3 = real"], ["1 = real", "2 = real", "4 = real"]])
def test_the_owner_labels_every_flag_exactly_once(words):
    with pytest.raises(SystemExit, match="REFUSED"):
        fair_judge.owners_rows(PICKED, JUDGES, words)


def test_with_fewer_than_10_flags_the_owner_gets_all_and_v4_comes_first():
    sheet = [{"id": str(n)} for n in range(14)]
    assert len(fair_judge.old.ten(sheet[:6], {"0"}, "seed")) == 6
    mine = {str(n) for n in range(4)}
    assert mine <= {r["id"] for r in fair_judge.old.ten(sheet, mine, "seed")}
    assert {r["id"] for r in fair_judge.old.ten(sheet, {str(n) for n in range(12)}, "seed")} <= {str(n) for n in range(12)}


def test_the_owners_page_never_shows_the_judges_labels():
    r = dict.fromkeys(fair_judge.old.COLUMNS, "") | {"id": "a", "company": "C <b>", "line": "Cash", "check": 5, "printed": "100", "compared_with": "1234567", "difference": "-5", "label": "SECRET", "reason": "SECRET"}
    text = fair_judge.ten_page([r])
    assert "SECRET" not in text and "1,234,567" in text and "<b>" not in text and "Your label" in text


def test_judging_again_needs_a_quote_from_the_filing():
    sheet, texts = [{"id": "a", "company": "C"}], lambda who: ["Certain amounts were reclassified in 2023."]
    good = {"id": "a", "label": "our mistake", "reason": "r", "quote": "amounts were  reclassified"}
    assert fair_judge.with_quotes([good], sheet, texts)[0]["quote"] == "amounts were reclassified"
    for quote in ("", "amounts", "amounts were restated"):
        with pytest.raises(SystemExit, match="word for word"):
            fair_judge.with_quotes([good | {"quote": quote}], sheet, texts)


def test_a_failed_save_leaves_nothing_and_a_finished_file_is_never_replaced(tmp_path):
    p = replace(fair.PRACTICE, records=tmp_path)
    with pytest.raises(ValueError):
        fair_judge.save(p.file("x.csv"), ["a"], [{"a": 1}, {"b": 2}])
    fair_judge.save(fair_judge.new(p, "x.csv"), ["a"], [{"a": 1}])
    with pytest.raises(SystemExit, match="never overwritten"):
        fair_judge.new(p, "x.csv")


# --- the scores ---
def test_no_score_without_the_owners_answer(tmp_path):
    p = replace(fair.PRACTICE, records=tmp_path)
    with pytest.raises(SystemExit, match="hasn't judged"):
        fair_score.owners_check(p)
    heldout.save(p.file("owner-skipped.json"), {"the owner's words": "go on"})
    assert "chose to go on" in fair_score.owners_check(p)[1]
    with open(p.file("owner.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fair_judge.OWNER_COLUMNS)
        w.writeheader()
        w.writerows(fair_judge.owners_rows(PICKED, JUDGES, ["1 = our mistake", "2 = real", "3 = our mistake"]))
    assert fair_score.owners_check(p)[1:] == ("disagreed on 1 of 3", 1)


def drawn(a, *covered):
    return {"plants": [{"fact_id": f"{a}{n}", "kind": "5%", "now": "1", "covered_by": c} for n, c in enumerate(covered)], "extra": []}


def test_each_table_counts_only_its_own_checks():
    rows = {a: row(a) for a in "ABCD"}
    rows["A"] = row("A", flag(2, "Total"), flag(5, "Sales"))
    names = {ident("A", 2, "Total"): "real"}

    def label_of(f):
        return names.get(flag_id(f), "our mistake")
    false = {g: fair_score.false_filings({a: fair_score.only(r, n) for a, r in rows.items()}, label_of) for g, n in fair.GROUPS.items()}
    assert false == {ALL: {}, FIRST: {}, FIVE: {"A": 1}}  # one real flag clears the filing for all five, but not for check 5


def test_a_filing_that_could_not_be_read_keeps_its_planted_errors_in_the_total():
    plan = {"A": drawn("A", "2", ""), "B": drawn("B", "2")}
    got = {g: {"result": CAUGHT, "wrongly_explained": ""} for g in fair.GROUPS}
    rows = {"A": row("A", plants=[x | {"outcomes": got} for x in plan["A"]["plants"]]), "B": {"company": "B", "accession": "B", "error": "IndexError"}}
    found = fair_score.errors(rows, plan, ALL)["this year"]
    assert [(e["accession"], e["result"], e["covered"]) for e in found] == [("A", CAUGHT, True), ("A", CAUGHT, False), ("B", CANT, True)]


def share(top, low, high, bottom=100):
    return Share(top, bottom, low, high)


@pytest.mark.parametrize("false, this_year, last_year, better", [
    (share(-9, -.13, -.04), share(0, None, None), share(1, 0, .02), True), (share(-9, -.2, 0), share(0, None, None), share(0, None, None), False),
    (share(3, .01, .05), share(0, None, None), share(0, None, None), False), (share(-9, -.13, -.04), share(-2, None, None), share(5, None, None), False),
    (share(-9, -.13, -.04), share(0, None, None), share(-2, None, None), False), (share(-9, -.13, -.04), share(-1, None, None), share(-1, None, None), True)])
def test_better_needs_all_three_conditions(false, this_year, last_year, better):
    d = {"false alarms by filing": false, "errors planted in this year's numbers caught": this_year, "errors planted in last year's numbers caught": last_year}
    assert ("was shown to be better" in fair_score.verdict(d, False)[-1]) == better
    assert fair_score.verdict(d, True)[-1].startswith("NOT DECIDED")


def test_the_owners_check_and_the_warning_stand_beside_the_false_alarms():
    rows = {v: {a: row(a, flag(5, "Sales")) for a in "ABCD"} for v in fair.VERSIONS}
    s = fair_score.table(ALL, rows, {a: drawn(a) for a in "ABCD"}, lambda f: "our mistake", Resampler(dict.fromkeys("ABCD", ("x", "y"))), " (UNRELIABLE)", "disagreed on 2 of 10")
    names = [r[0] for r in s.rows]
    at = names.index("False alarms by filing (UNRELIABLE)")
    assert names[at:at + 3] == ["False alarms by filing (UNRELIABLE)", "Wrong individual flags (UNRELIABLE)", "Owner's own check of the labels"]
    assert s.rows[at + 2][1:] == ["disagreed on 2 of 10"] * 2 and s.rows[at][1].startswith("4 of 4 (100%)")


def test_a_crash_on_a_planted_error_is_a_miss(monkeypatch):
    from auditor import checks
    from phase3 import plant

    class Quiet:
        def __init__(self, *_):
            pass

        def __enter__(self):
            pass

        def __exit__(self, *_):
            pass

    class Broken:
        def __init__(self, *_):
            pass

        def run(self):
            raise IndexError("x")
    monkeypatch.setattr(plant, "planted", Quiet)
    monkeypatch.setattr(checks, "Auditor", Broken)
    p = plant.Plant("A", "balance", "c", "l", "f", "5%", "1", "2", "2 5")
    assert {g: (x["result"], x["crashed"]) for g, x in fair.outcomes(None, None, [], p).items()} == dict.fromkeys(fair.GROUPS, (MISSED, "IndexError: x"))
    assert fair.outcomes(None, None, [], replace(p, now=""))[ALL]["result"] == plant.NOTHING


@pytest.mark.skipif(not (fair.PRACTICE.out / "run.json").exists(), reason="the rehearsal's results aren't on this PC")
def test_the_rehearsal_gives_the_first_tests_locked_results():
    for a in json.loads((fair.PRACTICE.out / "run.json").read_text(encoding="utf-8"))["filings"]:
        old, mine = heldout.read(heldout.OUT / fair.OLD / f"{a}.json"), heldout.read(fair.PRACTICE.out / fair.OLD / f"{a}.json")
        assert mine["results"] == old["results"]
        assert [(x["fact_id"], x["kind"], x["outcomes"][ALL]["result"]) for x in mine["plants"]] == [(x["fact_id"], x["kind"], x["result"]) for x in old["plants"]]


def test_every_table_is_also_shown_without_echostar(monkeypatch, tmp_path):
    p = fair.Place("fair test", tmp_path / "m.json", tmp_path / "list.csv", tmp_path / "out", tmp_path)
    names = {"A": "EchoStar CORP", "B": "Bee", "C": "Sea", "D": "Dee"}
    p.list.write_text("accession,company,industry,size,filled_group\n" + "".join(f"{a},{n},x,Large,Large\n" for a, n in names.items()), encoding="utf-8")
    rows = {v: {a: row(a, *([flag(5, "Sales")] if a in "AB" else [])) for a in names} for v in fair.VERSIONS}
    for a in names:
        heldout.save(p.out / "plants" / f"{a}.json", drawn(a))
    monkeypatch.setattr(fair_judge, "ready", lambda p: "seal")
    monkeypatch.setattr(fair_judge, "committed", lambda *a: None)
    monkeypatch.setattr(fair_judge, "rows", lambda p: rows)
    monkeypatch.setattr(fair_score, "owners_check", lambda p: ({}, "disagreed on 0 of 2", 0))
    fair_judge.save(p.file("flag-labels.csv"), fair_judge.old.LABEL_COLUMNS[:-2], [])
    found = {s.title: s for s in fair_score.report(p)}
    for title in ("All five checks", "Checks 1 to 4", "Check 5"):
        assert next(r for r in found[title].rows if r[0] == "False alarms by filing")[1].split(" (")[0].endswith("of 4")
        assert next(r for r in found[f"{title}, without EchoStar"].rows if r[0] == "False alarms by filing")[1].split(" (")[0].endswith("of 3")
    limits = " ".join(found["Limits"].before)
    assert all(w in limits for w in ("small insurers", "Two funds", "EchoStar"))
