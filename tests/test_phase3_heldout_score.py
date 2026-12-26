"""Scoring and judging of the held-out run, tested on the saved tuning results and on made-up data. No held-out filing is opened."""
import csv
import hashlib
import json
import subprocess
import time
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from auditor.edgar import Filing
from auditor.statements import Package, Report, Row, Statement
from auditor.xbrl import Context, Fact
from phase3 import false_alarms, heldout, plant, tune
from phase3 import heldout_judge as judge
from phase3 import heldout_score as score
from phase3.choose import HERE
from phase3.plant import CANT, CAUGHT, KINDS, MISSED, NOTHING, PRIOR

SAVED = (tune.OUT / "checks-v3.json").exists()
needs_tuning = pytest.mark.skipif(not SAVED, reason="the saved tuning results aren't in git")
A, B, C, D = (f"000000000{n}-24-00000{n}" for n in range(1, 5))


# --- the saved tuning results give the published numbers ---
@pytest.fixture(scope="module")
def run():
    return score.tuning()


@needs_tuning
def test_catch_rates_are_the_published_ones(run):
    """Every planted-error line of tuning-checks-v1, v2 and v3.txt, written again from this module's counts."""
    for tag in score.CHECKS:
        errors, lines = list(score.by_checks(run, tag).errors.values()), []
        for title, chosen in score.RATES:
            lines.append(f"planted errors, {title}")
            for name in (*KINDS, "all 7 kinds", PRIOR):
                c = score.counts([e for e in chosen(errors) if (e["kind"] != PRIOR if name == "all 7 kinds" else e["kind"] == name)])
                lines.append(f"  {name:15} caught {c['caught']:3} of {c['planted']:3} ({c['caught'] / max(c['planted'], 1):4.0%}), missed {c['missed']:3}, "
                             f"couldn't check {c['couldnt_check']:3} | explained wrongly {c['explained']:2}, wrong place {c['wrong_place']:2}, "
                             f"nothing planted {c['nothing']}")
        published = (HERE / f"tuning-{tag}.txt").read_text(encoding="utf-8").splitlines()
        start = published.index("planted errors, all lines")
        assert lines == published[start:start + len(lines)]


@needs_tuning
def test_flags_by_check_are_the_published_ones(run):
    published = (HERE / "tuning-checks-v3.txt").read_text(encoding="utf-8").splitlines()
    for r in (r for r in score.check_section(run).rows if r[0] == score.MAIN):
        found = dict(zip(("Pass", "Explained", "Explained: Math only, no note found", "Needs review", "Couldn't check"), r[2:7]))
        said = next(line for line in published if line.startswith(f"  check {r[1]}: ")).split(": ", 1)[1]
        assert all(f"{n} {label}" in said for label, n in found.items() if n) and sum(found.values()) == 72
    assert "  flagged: 8 of 72" in published
    assert Counter(score.by_checks(run, score.MAIN).filings.values()) == {score.FLAGGED: 8, score.QUIET: 64}


@needs_tuning
def test_false_alarms_are_the_published_ones(run):
    labels, sampler, lines = false_alarms.judged(), score.Resampler({a: c["group"] for a, c in run.companies.items()}), []
    for tag in score.CHECKS:
        lines += false_alarms.text(tag, score.after_judging(run.checks[tag], lambda f: labels.get(false_alarms.key(f), ""), sampler))
    assert lines == (HERE / "false-alarms-tuning.txt").read_text(encoding="utf-8").splitlines()


@needs_tuning
def test_corrected_filings_are_the_published_ones(run):
    published = (HERE / "tuning-checks-v3.txt").read_text(encoding="utf-8")
    rows = {r[0]: r for r in score.corrected_section(run, {})[0].rows}
    assert "real correction (outside what the checks test): 6 of 15 flagged" in published
    assert rows["real correction, outside what the checks test"][1:5] == [15, 9, 6, 6]
    assert rows["changed only before the notice, any label"][1:5] == [2, 0, 0, 0]


@needs_tuning
def test_the_whole_report_is_quick_and_the_same_every_time(run):
    labels, started = false_alarms.judged(), time.time()

    def text():
        return score.as_plain("x", score.report(run, lambda f: labels.get(false_alarms.key(f), "")))
    first = text()
    assert first == text()
    assert time.time() - started < 60
    assert "438 of 463" in first and "431 of 456" in first and "\u2014" not in first


# --- error margins ---
@pytest.mark.parametrize("k, n, low, high", [(0, 108, 0, 3.4), (0, 28, 0, 12.3), (5, 108, 1.5, 10.5), (108, 108, 96.6, 100), (1, 2, 1.3, 98.7), (5, 10, 18.7, 81.3)])
def test_exact_range(k, n, low, high):
    assert [round(100 * x, 1) for x in score.exact(k, n)] == [low, high]


def four_groups():
    return {f"{g}{n}": ("Industry", str(g)) for g in range(4) for n in range(3)}


def test_whole_companies_are_drawn_within_their_groups():
    groups = four_groups()
    s = score.Resampler(groups, 500)
    names = sorted(groups)
    assert s.draws.shape == (500, 12)
    for draw in s.draws[:50]:
        assert Counter(groups[names[i]] for i in draw) == Counter(groups.values())
    assert (s.draws == score.Resampler(groups, 500).draws).all()
    assert hashlib.sha256(s.draws.tobytes()).digest() != hashlib.sha256(s.draws[::-1].tobytes()).digest()


def test_errors_in_one_filing_move_together():
    """21 errors in each of 12 companies, where half the companies catch everything: the range is as wide as for 12 results, not 252."""
    groups = {str(n): ("one", "group") for n in range(12)}
    s = score.Resampler(groups)
    share = s.share({str(n): 21 for n in range(6)}, dict.fromkeys(groups, 21))
    assert share.value == 0.5 and share.low < 0.3 and share.high > 0.7


def test_all_or_nothing_uses_the_exact_range_for_companies():
    s = score.Resampler(four_groups())
    every = dict.fromkeys(four_groups(), 21)
    assert (s.share(every, every).low, s.share(every, every).high) == score.exact(12, 12)
    assert s.share({}, every).high == score.exact(0, 12)[1]
    whole_groups = s.share(dict.fromkeys(sorted(every)[:6], 21), every)  # two groups catch everything and two nothing
    assert whole_groups.value == 0.5 and whole_groups.low is None and "no range" in whole_groups.range()
    assert s.share({}, {}).value is None and s.share({}, {}).range() == "nothing to count"


def test_a_company_alone_in_its_group_still_varies():
    s = score.Resampler({"a": (1, 1), "b": (1, 2), "c": (1, 3)})
    assert s.alone == 3 and len(set(map(tuple, s.draws))) > 1
    assert s.share({"a": 1}, {"a": 1, "b": 1, "c": 1}).low == 0


def test_differences_use_the_same_draws_for_both_versions():
    s, every = score.Resampler(four_groups()), dict.fromkeys(four_groups(), 10)
    one, other = {a: 5 + i % 3 for i, a in enumerate(every)}, {a: 4 + i % 3 for i, a in enumerate(every)}
    d = s.difference(one, other, every)
    assert d.value == pytest.approx(0.1) and "no range" in d.note  # always exactly 1 more in each filing
    assert "the same in every filing" in s.difference(one, one, every).note
    mixed = s.difference({a: 10 for a in list(every)[::2]}, {}, every)
    assert mixed.low < mixed.value == 0.5 < mixed.high


# --- made-up results ---
def an_error(accession=A, kind="1%", statement="balance", covered="1", was="100000", now="101000", concept="us-gaap_Assets"):
    return {"accession": accession, "statement": statement, "concept": concept, "label": "Total assets", "fact_id": "f1", "kind": kind, "was": was, "now": now,
            "covered_by": covered}


def flagged_test(name="Balance sheet: Total assets", printed="100", difference="7", parts=(("Cash", "93"),), period="2023-12-31"):
    return {"name": name, "label": "Needs review", "note": "", "period": period, "printed": printed, "difference": difference, "parts": [list(p) for p in parts]}


def a_row(accession, tests=(), check=1, plants=()):
    results = [{"check": n, "label": "Needs review" if tests and n == check else "Pass", "summary": "9 of 10 comparisons match" if n == check else "0 of 0 comparisons match",
                "tests": list(tests) if n == check else []} for n in range(1, 6)]
    return {"company": f"Company {accession[9:10]}", "accession": accession, "results": results, "plants": list(plants)}


def scored(p, result, explained="", wrong=""):
    return p | {"result": result, "caught_by": "", "wrongly_explained": explained, "wrong_place": wrong}


def made_up(**changes):
    companies = {a: {"company": f"Company {a[9:10]}", "industry": "Health", "size": "Large", "group": ("Health", "Large")} for a in (A, B, C)}
    plants = [an_error(a, k) for a in (A, B, C) for k in ("1%", "5%")]
    rows = {A: a_row(A, [flagged_test()], plants=[scored(plants[0], CAUGHT), scored(plants[1], MISSED, "quote")]),
            B: a_row(B, plants=[scored(plants[2], CANT), scored(plants[3], CAUGHT)]), C: {"company": "Company 3", "error": "ValueError: unreadable"}}
    values = {"title": "made up", "companies": companies, "checks": dict.fromkeys(score.CHECKS, rows), "corrected": [],
              "corrected_checks": {v: {} for v in score.CHECKS}, "plants": plants, "dqc": {}, "dqc_copies": [], "dqc_corrected": {}, "ai": {}}
    return score.Run(**(values | changes))


def test_an_unreadable_filing_stays_in_both_totals():
    v = score.by_checks(made_up(), score.MAIN)
    assert v.filings == {A: score.FLAGGED, B: score.QUIET, C: score.NOT_RUN}
    c = score.counts(list(v.errors.values()))
    assert (c["planted"], c["caught"], c["missed"], c["couldnt_check"], c["explained"]) == (6, 2, 1, 3, 1)


def test_an_error_that_changed_nothing_is_not_in_the_total():
    p = an_error(now="")
    v = score.by_checks(made_up(plants=[p], checks=dict.fromkeys(score.CHECKS, {})), score.MAIN)
    assert score.counts(list(v.errors.values()))["planted"] == 0 and next(iter(v.errors.values()))["result"] == NOTHING


@pytest.mark.parametrize("was, now, size", [("1000", "1005", "under 0.75%"), ("1000", "990", "0.75% to 3%"), ("-1000", "-1050", "3% to 10%"), ("1000", "800", "10% to 50%"),
                                            ("1000", "-1000", "50% or more"), ("0", "5", score.FROM_ZERO)])
def test_actual_size(was, now, size):
    assert score.size_of({"was": was, "now": now}) == size


# --- DQC ---
OLD = {"rule": "DQC.US.0126.9590", "level": "error", "message": "[DQC.US.0126.9590] The value of the concept us-gaap:Liabilities of 500 should be equal to the sum. The sum is 400. "
       "Period :2023-12-31 Dimensions : us-gaap:AAxis=x:BMember, us-gaap:CAxis=x:DMember : - Loans 100 + Notes 500 - x-20231231_htm.xml 12"}


def test_an_old_finding_with_new_amounts_is_not_new():
    changed = OLD | {"message": OLD["message"].replace("sum is 400", "sum is 405").replace("Loans 100", "Loans 95")}
    assert score.dqc_score.new_findings([OLD], [changed])  # the reason this module doesn't use that one
    assert score.not_there_before([OLD], [changed]) == []


def test_dqc_prints_dimensions_in_any_order():
    turned = OLD | {"message": OLD["message"].replace("us-gaap:AAxis=x:BMember, us-gaap:CAxis=x:DMember", "us-gaap:CAxis=x:DMember, us-gaap:AAxis=x:BMember")}
    assert score.not_there_before([OLD], [turned]) == []


def test_dqc_punctuation_that_moves_with_the_order_is_ignored():
    """DQC puts a colon after the first member it lists, and which one is first changes from run to run."""
    one, two = OLD | {"message": OLD["message"] + " x:Wages: x:Repairs"}, OLD | {"message": OLD["message"] + " x:Repairs: x:Wages"}
    assert score.dqc_score.in_any_order(one) == score.dqc_score.in_any_order(two)
    assert score.not_there_before([one], [two]) == []


def test_a_finding_about_another_line_period_or_a_second_one_is_new():
    for found in (OLD["message"].replace("Liabilities", "Assets"), OLD["message"].replace("2023-12-31 D", "2022-12-31 D")):
        assert len(score.not_there_before([OLD], [OLD, OLD | {"message": found}])) == 1
    assert len(score.not_there_before([OLD], [OLD, OLD])) == 1


def test_ranges_in_an_old_message_are_amounts_too():
    old = {"rule": "DQC.US.0227.1", "message": "EPS of 4.17 equals 4.3001. Fact Intervals list(4.165, 4.175) Calculated list(4.3 (rounded 4d))"}
    assert score.not_there_before([old], [old | {"message": old["message"].replace("4.3001", "5.1").replace("list(4.3 ", "list(5.1 ")}]) == []


@pytest.mark.parametrize("message, name, value, found", [
    ("us-gaap:Assets has a value of -1,234,000 which", "Assets", "-1234000", True),
    ("us-gaap:Assets has a value of -1,234,000 which", "Assets", "1234000", False),
    ("us-gaap:AssetsNet has a value of 1,234", "Assets", "1234", False),
    ("Liabilities and Equity with a value of 5,487,475. These", "Liabilities and Equity", "5487475", True),
    ("Assets with a value of 1,234.50 is", "Assets", "1234.5", True),
    ("Assets of 11,234 is", "Assets", "1234", False),
    ("anything 5", "", "5", False)])
def test_a_message_has_to_give_the_name_and_the_number(message, name, value, found):
    assert score.says(message, name, Decimal(value)) is found


class Lines:
    """A report with one total made of two lines."""
    def __init__(self):
        c = Context(None, date(2023, 12, 31))
        rows = [Row(n, 0, f"us-gaap_{n}", [Fact(f"us-gaap_{n}", c, Decimal(v), "0", "USD", n)]) for n, v in (("Assets", 300), ("Cash", 100))]
        self.statements = [Statement("balance", "", [c], rows)]


def test_dqc_catches_a_line_or_a_total_it_feeds(monkeypatch):
    monkeypatch.setattr(score, "feeds", lambda report, kind, concept: {concept, "us-gaap_Assets"})
    monkeypatch.setattr(score, "standard_labels", lambda year: {"us-gaap_Assets": "Assets, Total"})
    monkeypatch.setattr(score.dqc_score, "numbers_only", lambda findings: findings)
    monkeypatch.setattr(score.dqc_score, "caught", lambda *a: False)
    p = an_error(concept="us-gaap_Cash", was="100", now="101")

    def copy(kind, message):
        return {"plant": p | {"kind": kind}, "year": 2023, "findings": [{"rule": "DQC.US.0118.1", "message": message}] if message else []}
    copies = [copy("1%", "us-gaap:Cash of 101"), copy("5%", "Assets, Total with a value of 300 is not"), copy("20%", "us-gaap:Debt of 101"), copy("0.5%", ""),
              {"plant": p | {"kind": "wrong sign"}, "could_not_run": "memory"}, {"plant": p | {"kind": "wrong year", "now": ""}, "nothing_planted": True}]
    few, every, _ = score.by_dqc(made_up(dqc={A: {"findings": []}, B: {"could_not_run": "x"}}, dqc_copies=copies), lambda a: Lines())
    assert few.filings == {A: score.QUIET, B: score.NOT_RUN, C: score.NOT_RUN}
    results = {k[2]: (e["result"], e["wrong_place"], e["ran"]) for k, e in few.errors.items()}
    assert results == {"1%": (CAUGHT, "", True), "5%": (CAUGHT, "", True), "20%": (MISSED, "yes", True), "0.5%": (MISSED, "", True),
                       "wrong sign": (CANT, "", False), "wrong year": (NOTHING, "", True)}


# --- the AI, the combined version and the four-way comparison ---
def answer(line="", problem=""):
    return {"line": line, "problem": problem}


def test_ai_results():
    e = {"plant": an_error(), "planted": answer("B2"), "result": MISSED}
    v = score.by_ai(made_up(ai={A: {"unchanged": answer("B1"), "errors": [e]}, B: {"unchanged": answer(problem="no readable answer"), "errors": []},
                                C: {"unchanged": answer(problem="couldn't run: the statements are too long"), "errors": []}, D: {"error": "x", "errors": []}}))
    assert v.filings == {A: score.FLAGGED, B: score.NO_ANSWER, C: score.NOT_RUN, D: score.NOT_RUN}
    assert v.errors[score.error_key(an_error())]["wrong_place"] == "yes"


def test_combined_is_either_one():
    keys = [score.error_key(an_error(kind=k)) for k in KINDS[:5]]

    def version(filings, results):
        return score.Version("x", filings, {k: score.outcome(an_error(kind=k[2]), r) for k, r in zip(keys, results)})
    mine = version({A: score.QUIET, B: score.FLAGGED, C: score.NOT_RUN}, (CAUGHT, MISSED, CANT, CANT, NOTHING))
    dqc = version({A: score.FLAGGED, B: score.NOT_RUN, C: score.NOT_RUN}, (MISSED, CAUGHT, MISSED, CANT, NOTHING))
    both = score.combine("both", mine, dqc)
    assert both.filings == {A: score.FLAGGED, B: score.FLAGGED, C: score.NOT_RUN}
    assert [both.errors[k]["result"] for k in keys] == [CAUGHT, CAUGHT, MISSED, CANT, NOTHING]


def test_four_way_uses_only_what_all_four_ran():
    p = [an_error(a, "1%") for a in (A, B, C)] + [an_error(A, "5%")]
    ai = {a: {"unchanged": answer(), "errors": [{"plant": an_error(a, "1%"), "planted": answer(), "result": MISSED}]} for a in (A, B)}
    ai[A]["errors"].append({"plant": an_error(A, "5%"), "planted": answer(problem="couldn't run: x"), "result": CANT})
    run = made_up(plants=p, ai=ai, dqc={A: {"findings": []}, B: {"could_not_run": "x"}, C: {"findings": []}},
                  dqc_copies=[{"plant": x, "year": 2023, "findings": []} for x in p])
    mine, (few, every, _), model = score.by_checks(run, score.MAIN), score.by_dqc(run, None), score.by_ai(run)
    versions = [mine, few, every, model, score.combine(score.COMBINED, mine, few), score.combine(score.COMBINED_ALL, mine, every)]
    sections = score.four_way(versions, {a: c["group"] for a, c in run.companies.items()})
    assert "1 filings and 1 planted errors" in sections[0].before[1]
    assert {r[1].split(" of ")[1] for r in sections[1].rows} == {"1"}


# --- real corrections ---
def corrected(label, group, early="no", accession=A):
    return {"company": "X", "accession": accession, "label": label, "changed_only_before_notice": early, "group": group, "why": ""}


def corrected_notes(rows):
    return score.corrected_section(made_up(corrected=rows, corrected_checks=dict.fromkeys(score.CHECKS, {A: a_row(A, [flagged_test()])})), {})[0]


def test_only_real_corrections_the_checks_test_have_a_catch_rate():
    text = " ".join(corrected_notes([corrected("real correction", "within"), corrected("real correction", "outside", accession=B)]).after)
    assert "checks-v3 caught 1 of the 1 real corrections" in text
    assert "no catch rate" in " ".join(corrected_notes([corrected("real correction", "outside")]).after)
    assert "no catch rate" in " ".join(corrected_notes([corrected("real correction", "within", early="yes")]).after)
    assert "haven't been put in groups" in " ".join(corrected_notes([corrected("real correction", score.NOT_GROUPED)]).after)


# --- the runner's saved files ---
@pytest.fixture
def saved(tmp_path):
    out = tmp_path / "data" / "heldout"
    lists = {"main": [A, B], "corrected": [C], "ai": [B]}
    heldout.save(out / "run.json", {"filings": lists})
    p = an_error()
    for v in score.CHECKS:
        heldout.save(out / v / f"{A}.json", a_row(A, [flagged_test()], plants=[scored(p, CAUGHT)]))
        heldout.save(out / v / f"{B}.json", {"company": "Company 2", "error": "x"})
        heldout.save(out / v / f"{C}.json", a_row(C))
    heldout.save(out / "plants" / f"{A}.json", {"plants": [p], "dqc_statement": "balance"})
    heldout.save(out / "plants" / f"{B}.json", {"error": "x", "plants": [], "dqc_statement": ""})
    for a in (A, B, D):  # D isn't on the run's list
        heldout.save(out / "dqc-unchanged" / f"{a}.json", {"plant": None, "year": 2023, "findings": []})
    heldout.save(out / "dqc-planted" / f"{A}.json", {"copies": [{"plant": p, "year": 2023, "findings": []}]})
    heldout.save(out / "ai" / f"{B}.json", {"unchanged": answer(), "errors": []})
    return out


def test_the_runners_layout_is_read(saved):
    run = score.held_out(saved, [])
    assert set(run.checks[score.MAIN]) == {A, B} and set(run.corrected_checks[score.MAIN]) == {C}
    assert set(run.dqc) == {A, B} and len(run.dqc_copies) == len(run.plants) == 1 and set(run.ai) == {B}


def test_the_runs_own_groups_are_used(saved, monkeypatch):
    row = {"original": C, "company": "Company 3", "label": "real correction", "changed_only_before_notice": "no"}
    monkeypatch.setattr(score, "rows_of", lambda path, real=score.rows_of: [row] if path.name == "labels.csv" else real(path))
    assert score.held_out(saved, []).corrected[0]["group"] == score.NOT_GROUPED
    heldout.save(saved / "groups" / f"{C}.json", {"label": "real correction", "group": "within", "why": "because"})
    assert score.held_out(saved, []).corrected[0]["group"] == "within"


def commit(root, *names):
    for command in (["init", "-q"], ["add", *names], ["-c", "user.name=t", "-c", "user.email=t", "commit", "-qm", "x"]):
        subprocess.run(["git", *command], cwd=root, check=True, capture_output=True)


def test_nothing_starts_before_the_fingerprint_is_committed(saved, tmp_path):
    print_ = tmp_path / "phase3" / heldout.FINGERPRINT
    with pytest.raises(SystemExit, match="doesn't exist"):
        score.sealed(saved, print_, tmp_path)
    names = sorted(p.relative_to(saved).as_posix() for p in saved.rglob("*.json"))
    files = {n: heldout.sha((saved / n).read_bytes()) for n in names}
    whole = heldout.sha("\n".join(f"{v}  {k}" for k, v in files.items()).encode())
    heldout.save(print_, {"files": files, "all": whole})
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    with pytest.raises(SystemExit, match="isn't committed"):
        score.sealed(saved, print_, tmp_path)
    commit(tmp_path, "phase3")
    assert score.sealed(saved, print_, tmp_path) == whole
    good = print_.read_text(encoding="utf-8")
    print_.write_text(good + " ", encoding="utf-8")
    with pytest.raises(SystemExit, match="isn't committed"):
        score.sealed(saved, print_, tmp_path)
    print_.write_text(good, encoding="utf-8")
    (saved / "ai" / f"{B}.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="no longer matches"):
        score.sealed(saved, print_, tmp_path)


def test_the_real_sheet_and_report_are_refused_now():
    """Until the run is finished and its fingerprint committed, both commands stop before opening anything."""
    if (HERE / heldout.FINGERPRINT).exists():
        pytest.skip("the held-out run is finished")
    for command in (lambda: score.main([]), lambda: judge.main(["sheet"])):
        with pytest.raises(SystemExit, match="REFUSED"):
            command()


def test_the_working_copy_of_the_checks_has_to_be_the_frozen_one(monkeypatch):
    monkeypatch.setattr(score, "git", lambda *a: subprocess.CompletedProcess(a, 0, stdout=""))
    score.same_checks()
    monkeypatch.setattr(score, "git", lambda *a: subprocess.CompletedProcess(a, 0, stdout=" M auditor/checks.py"))
    with pytest.raises(SystemExit, match="aren't those of checks-v3"):
        score.same_checks()


# --- labels ---
def save_labels(folder, rows):
    judge.save(folder / "sheet.csv", ["id", "both_found"], [{"id": i, "both_found": f} for i, f, *_ in rows])
    judge.save(folder / "labels.csv", ["id", "label", "owner_label"], [{"id": i, "label": a, "owner_label": b} for i, _, a, b in rows])
    return score.final_labels(folder / "sheet.csv", folder / "labels.csv")


def test_labels(tmp_path):
    out = save_labels(tmp_path, [("1", "yes", "real", ""), ("2", "yes", "real", "our mistake"), ("3", "no", "real", ""), ("4", "yes", "", ""), ("5", "no", "", "real")])
    assert {k: v["final"] for k, v in out.items()} == {"1": "real", "2": "our mistake", "3": "can't tell", "4": "", "5": "real"}
    assert (out["2"]["first"], out["5"]["first"]) == ("real", "can't tell")
    with pytest.raises(SystemExit, match="unknown label"):
        save_labels(tmp_path, [("1", "yes", "fine", "")])
    with pytest.raises(SystemExit, match="twice"):
        save_labels(tmp_path, [("1", "yes", "real", ""), ("1", "yes", "real", "")])


def test_cant_tell_and_no_label_are_false_alarms():
    tests = [flagged_test(name=f"Balance sheet: Line {n}") for n in range(4)]
    rows = {A: a_row(A, tests), B: a_row(B, tests[:1]), C: a_row(C, [flagged_test()], check=5)}
    label = {(A, "Line 0"): "real", (A, "Line 1"): "our mistake", (A, "Line 2"): "can't tell", (C, "Total assets"): "real"}
    s = score.after_judging(rows, lambda f: label.get((f["accession"], f["line"].split(": ")[1]), ""), score.Resampler({a: (1, 1) for a in (A, B, C, D)}))
    assert (s["flags"], s["false_flags"], s["cant_tell_flags"], s["unlabelled"], s["contradict_flags"], s["changed_flags"]) == (6, 4, 1, 2, 1, 1)
    assert (s["flagged"], s["false_filings"], s["filings_with_a_false_flag"], s["contradict_filings"], s["changed_only_filings"]) == (3, 1, 2, 1, 1)
    assert s["per_1000"].value == pytest.approx(1000 * 4 / 30) and s["by_filing"].value == 0.25


# --- the judging sheet ---
Y23, Y22, IN22 = Context(None, date(2023, 12, 31)), Context(None, date(2022, 12, 31)), Context(date(2022, 1, 1), date(2022, 12, 31))
PAGE = """<html><body><div style="display:none"><ix:header><xbrli:context id="c22"><xbrli:period><xbrli:instant>2022-12-31</xbrli:instant></xbrli:period></xbrli:context>
</ix:header></div><p>We reclassified certain prior year amounts of cash to conform to the current presentation of our accounts.</p>
<p>Nothing else in this long sentence is about any of the numbers, lines or words that are looked for.</p>
<table>
<tr><td>Total assets</td><td><ix:nonFraction id="f1" name="us-gaap:Assets" contextRef="c23" scale="3">300</ix:nonFraction></td></tr>
<tr><td>Cash &lt;b&gt;</td><td><ix:nonFraction id="f2" name="us-gaap:Cash" contextRef="c23" scale="3">100</ix:nonFraction></td></tr>
<tr style="display:none"><td>Hidden</td><td><ix:nonFraction id="f3" name="us-gaap:Debt" contextRef="c23" scale="3">193</ix:nonFraction></td></tr>
<tr><td>Assets, total, a year before</td><td>$ <ix:nonFraction name="us-gaap:Assets" contextRef="c22" scale="3">(1,250)</ix:nonFraction></td></tr>
</table></body></html>"""


def a_report(page=PAGE, accession=A):
    def fact(name, context, value, fact_id):
        return Fact(f"us-gaap_{name}", context, Decimal(value), "-3", "USD", fact_id)
    facts = [fact("Assets", Y23, 300000, "f1"), fact("Cash", Y23, 100000, "f2"), fact("Debt", Y23, 193000, "f3"), fact("Assets", Y22, -1250000, None)]
    by_place = {(f.concept, f.context): [f] for f in facts}
    filing = Filing("X", "X", 1, accession, "10-K", "", "", "x.htm")
    rows = [Row(label, 0, f"us-gaap_{c}", [by_place.get((f"us-gaap_{c}", y), [None])[0] for y in (Y23, Y22)]) for label, c in
            (("Total assets", "Assets"), ("Cash <b>", "Cash"), ("Hidden", "Debt"))]
    package = Package(filing, by_place, {}, {}, {}, b"", {"x.htm": page.encode()}, {})
    return Report(filing, {}, [Statement("balance", "", [Y23, Y22], rows)], package)


def test_numbers_are_quoted_from_the_visible_page():
    pages = judge.Pages(a_report())
    found = pages.find("Total assets", Decimal(300000), "2023-12-31", "balance")
    assert (found.shown, found.row) == ("300", "Total assets 300") and found.link.endswith("/x.htm#f1") and found.where == "Balance sheet, x.htm"
    assert pages.find("Total assets", Decimal(300000), "2022-12-31", "balance") is None  # another year
    assert pages.find("Hidden", Decimal(193000), "2023-12-31", "balance") is None  # no reader can see it


def test_a_number_whose_data_has_no_id_is_still_found():
    found = judge.Pages(a_report()).find("Total assets", Decimal(-1250000), "2022-12-31", "balance")
    assert found.shown == "$ (1,250)" and "#:~:text=Assets" in found.link


def flag(**changes):
    row = a_row(A, [flagged_test(**({"printed": "300000", "difference": "200000", "parts": (("Cash <b>", "100000"),)} | changes))])
    return row


def test_the_sheet_merges_versions_and_does_not_name_them():
    second = flagged_test(printed="300000", difference="107000", parts=(("Cash <b>", "100000"), ("Hidden", "93000")))
    both = flag()
    both["results"][0]["tests"].append(second)
    run = made_up(checks={"checks-v1": {A: both}, "checks-v2": {A: flag()}, "checks-v3": {A: flag()}})
    sheet, hits = judge.build(run, lambda a: (judge.Pages(a_report()), None))
    assert len(sheet) == 2 and "checks-v" not in json.dumps(sheet) + json.dumps(hits) and not {"version", "versions"} & set(judge.COLUMNS)
    one = next(r for r in sheet if r["difference"] == "200000")
    assert (one["printed_as"], one["compared_as"], one["compared_with"], one["both_found"]) == ("300", "100", "100000", "yes")
    lost = next(r for r in sheet if r["difference"] == "107000")
    assert lost["both_found"] == "no" and "Hidden: 93000" in lost["not_found"]
    assert {i for h in hits for i in h["flags"].split()} == {r["id"] for r in sheet}


def test_last_years_number_comes_from_last_years_filing():
    row = a_row(A, [flagged_test(printed="300000", difference="100000", parts=(("Last year's filing", "200000"),))], check=5)
    before = a_report(PAGE.replace(">300<", ">200<"), B)
    old = before.package.facts.pop(("us-gaap_Assets", Y23))[0]
    fact = Fact(old.concept, old.context, Decimal(200000), "-3", "USD", "f1")
    before.package.facts[old.concept, old.context], before.statements[0].rows[0].cells[0] = [fact], fact
    run = made_up(checks=dict.fromkeys(score.CHECKS, {A: row}))
    (one,), _ = judge.build(run, lambda a: (judge.Pages(a_report()), judge.Pages(before)))
    assert (one["printed_as"], one["compared_as"], one["compared_with_is"]) == ("300", "200", judge.LAST_YEAR) and B.replace("-", "") in one["compared_links"]
    (alone,), _ = judge.build(run, lambda a: (judge.Pages(a_report()), None))
    assert alone["both_found"] == "no"


@pytest.mark.parametrize("text", ["reclassified", "restated", "revised", "corrected", "recast", "conform", "adopted", "accounting standard", "discontinued", "immaterial", "rounding", "restatement", "correction",
                                  "material weakness", "misstatement", "an error"])
def test_every_word_of_the_rule_is_searched(text):
    assert judge.WORDS.search(f"It was {text} here")


def test_notes_are_searched_for_the_line_the_numbers_and_the_difference():
    pattern = judge.search({"line": "Balance sheet: Total assets", "printed": "300000", "difference": "123000"})
    assert all(pattern.search(t) for t in ("the total assets were", "300,000", "of 300 thousand", "177,000", "a change of 123,000"))
    assert not any(pattern.search(t) for t in ("1,300,000", "300,000,000", "3.00", "totals of assets"))


def rows_in(path):
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_two_empty_rounds_are_written_once_and_filled_in_only_when_a_number_is_missing(tmp_path):
    sheet = [dict.fromkeys(judge.COLUMNS, "") | {"id": str(n), "company": f"C{n % 4}", "both_found": "no" if n == 2 else "yes"} for n in range(12)]
    judge.write(sheet, [], tmp_path, "seed")
    one, two = rows_in(tmp_path / judge.FIRST.name), rows_in(tmp_path / judge.SECOND.name)
    assert [r["label"] for r in one] == ["can't tell" if n == 2 else "" for n in range(12)]
    assert sorted(r["id"] for r in two) == sorted(r["id"] for r in one) and [r["id"] for r in two] != [r["id"] for r in one]
    assert "label_1" not in two[0]  # nothing about the first round is in the second file
    with pytest.raises(SystemExit, match="never overwritten"):
        judge.write(sheet, [], tmp_path)


def rounds(*pairs):
    sheet = [dict.fromkeys(judge.COLUMNS, "") | {"id": str(n)} for n in range(len(pairs))]
    made = [[{"id": str(n), "label": p[k], "reason": f"r{k}"} for n, p in enumerate(pairs)] for k in (0, 1)]
    return sheet, *made


def test_two_labels_that_disagree_are_cant_tell():
    rows = judge.combined(*rounds(("real", "real"), ("real", "our mistake"), ("our mistake", "our mistake"), ("can't tell", "real")))
    assert [r["label"] for r in rows] == ["real", "can't tell", "our mistake", "can't tell"]
    assert (rows[1]["label_1"], rows[1]["label_2"], rows[1]["reason_2"]) == ("real", "our mistake", "r1")
    rows[2]["reason_1"] = judge.NOT_FOUND
    text = judge.agreement(rows)
    assert "disagreed on 2 of 3 flags (66.7%)" in text and "1 real then our mistake" in text and "1 more were can't tell from the start" in text


@pytest.mark.parametrize("spoil", ["empty", "unknown", "missing", "twice"])
def test_unfinished_rounds_are_refused(spoil):
    sheet, one, two = rounds(("real", "real"), ("real", "real"))
    if spoil in ("empty", "unknown"):
        two[1]["label"] = {"empty": "", "unknown": "fine"}[spoil]
    else:
        two = two[:1] if spoil == "missing" else [*two, two[0]]
    with pytest.raises(SystemExit, match="REFUSED"):
        judge.combined(sheet, one, two)


def test_the_ten_are_drawn_by_the_fingerprint_and_from_the_main_version_first():
    sheet = [{"id": str(n)} for n in range(40)]
    main = {str(n) for n in range(20)}
    picked = [r["id"] for r in judge.ten(sheet, main, "a")]
    assert len(set(picked)) == 10 and set(picked) <= main and picked == [r["id"] for r in judge.ten(sheet[::-1], main, "a")]
    assert picked != [r["id"] for r in judge.ten(sheet, main, "b")]
    assert {"1", "2"} < {r["id"] for r in judge.ten(sheet, {"1", "2"}, "a")}


def test_wrong_flags_are_always_beside_the_rate_by_filing():
    run = made_up(checks=dict.fromkeys(score.CHECKS, {A: flag()}))
    sampler = score.Resampler({a: c["group"] for a, c in run.companies.items()})
    rows = [r[0] for r in score.judged_sections(run, lambda f: "our mistake", sampler, "")[0].rows]
    assert rows.index("Wrong individual flags") == rows.index("False alarms by filing") + 1
    header = score.count_section(run, score.by_checks(run, score.MAIN), "industry", lambda f: "our mistake").header
    assert header.index("Wrong individual flags") == header.index("False alarms by filing") + 1


def test_filing_text_is_escaped_on_the_public_page():
    run = made_up(checks=dict.fromkeys(score.CHECKS, {A: flag()}))
    sheet, _ = judge.build(run, lambda a: (judge.Pages(a_report()), None))
    sheet[0]["company"] = "Mama's #1"
    text = judge.page(sheet, [], {})
    assert "## Mama's #1:" in text and "<b>" not in text and "&lt;b&gt;" in text and "Label: none yet" in text


def test_tables_are_escaped_and_carry_the_warning():
    section = score.Section("T", ["a", "b"], [["x|y", "<i>"]], ["before"], ["after"])
    text = score.as_markdown("Title", [section])
    assert "| x\\|y | \\<i\\> |" in text and score.WARNING in text and score.WARNING in score.as_plain("Title", [section])


def test_every_plant_field_is_kept():
    assert set(plant.Plant.__dataclass_fields__) < set(score.outcome(an_error(), CAUGHT))
