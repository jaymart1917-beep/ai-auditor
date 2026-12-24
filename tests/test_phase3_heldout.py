"""The held-out runner, tested without any held-out filing: made-up lists, made-up results, and a dry run on tuning filings."""
import csv
import json
import subprocess
import sys
from dataclasses import asdict

import pytest

from phase3 import frozen, heldout, heldout_steps, plant, turns
from phase3.dqc_tune import number_rules

A, B, C, OTHER = "0000000001-24-000001", "0000000002-24-000002", "0000000003-24-000003", "0000000009-24-000009"
PRINTS = {**json.loads(frozen.LOCK.read_text(encoding="utf-8")), "phase3/plant.py": "x"}
ENGINE = json.loads((heldout.HERE / "ai-setup.json").read_text(encoding="utf-8"))["engine"]
FILINGS = {"main": [A, B], "corrected": [C], "ai": [B]}


def entry(part, company, accession, role="10-K", problem=""):
    return {"set": part, "role": role, "company": company, "cik": 1, "form": "10-K", "filed": "", "period": "", "accession": accession, "problem": problem}


@pytest.fixture
def place(tmp_path, monkeypatch):
    """The runner with every file in a temporary folder and a made-up list of filings."""
    records, manifest = tmp_path / "records", tmp_path / "filings.json"
    rows = [entry("held-out", "One", A), entry("held-out", "Two", B), entry("held-out, corrected", "Three", C), entry("tuning", "Other", OTHER)]
    manifest.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(heldout, "MANIFEST", manifest)
    monkeypatch.setattr(heldout, "fingerprints", lambda: dict(PRINTS))
    monkeypatch.setattr(heldout, "git", lambda *a: "" if a[0] == "status" else "abc1234")
    return records, tmp_path / "heldout", manifest


def start(place, engine=ENGINE, filings=FILINGS):
    return heldout.begin(place[0], place[1], filings, lambda: engine)


# The held-out set stays closed

def test_the_project_has_no_approval_from_a_test():
    """The approval is the project owner's. If it exists, it has to be a real one."""
    file = heldout.HERE / heldout.APPROVED
    assert not file.exists() or json.loads(file.read_text(encoding="utf-8"))["approved"] is True


@pytest.mark.parametrize("body", [None, {"approved": False, "dry_run": True}, {}])
def test_held_out_filings_cannot_be_opened_without_approval(place, monkeypatch, body):
    from phase3.heldout_files import HeldOutOnly
    monkeypatch.setattr(heldout, "HERE", place[0])
    if body is not None:
        heldout.save(place[0] / heldout.APPROVED, body)
    with pytest.raises(SystemExit, match="closed"):
        HeldOutOnly()


def test_the_reader_opens_only_held_out_filings(place, monkeypatch):
    from auditor.edgar import EdgarError
    from phase3.heldout_files import HeldOutOnly
    monkeypatch.setattr(heldout, "HERE", place[0])
    heldout.save(place[0] / heldout.APPROVED, {"approved": True})
    edgar = HeldOutOnly()
    with pytest.raises(SystemExit, match="isn't in the held-out set"):
        edgar.get(f"https://www.sec.gov/Archives/edgar/data/1/{OTHER.replace('-', '')}/index.json")
    with pytest.raises(EdgarError, match="Not in the cache"):  # allowed, but made up
        edgar.get(f"https://www.sec.gov/Archives/edgar/data/1/{A.replace('-', '')}/index.json")


def test_run_refuses_before_reading_any_list(place, monkeypatch):
    monkeypatch.setattr(heldout, "HERE", place[0])
    monkeypatch.setattr(heldout, "companies", lambda *a: pytest.fail("no list may be read"))
    with pytest.raises(SystemExit, match="hasn't been approved"):
        heldout.run()


# The approval

def test_approval_records_the_commit_and_the_fingerprints(place):
    assert heldout.approve(*place[:2]) == 0
    saved = heldout.read(place[0] / heldout.APPROVED)
    assert (saved["approved"], saved["commit"], saved["fingerprints"]) == (True, "abc1234", PRINTS)
    assert not place[1].exists()  # nothing ran


@pytest.mark.parametrize("line, refused", [(" M phase3/plant.py", True), ("?? app/", True), ("?? phase3/heldout-approved.json", False)])
def test_approval_needs_everything_committed(place, monkeypatch, line, refused):
    monkeypatch.setattr(heldout, "git", lambda *a: line if a[0] == "status" else "abc1234")
    if refused:
        with pytest.raises(SystemExit, match="aren't committed"):
            heldout.approve(*place[:2])
        assert not (place[0] / heldout.APPROVED).exists()
    else:
        assert heldout.approve(*place[:2]) == 0


@pytest.mark.parametrize("change, why", [({"checks-v3": "moved"}, "checks-v3 isn't the version"), ({"phase3/plant.py": "missing"}, "is missing")])
def test_approval_needs_the_frozen_versions(place, monkeypatch, change, why):
    monkeypatch.setattr(heldout, "fingerprints", lambda: PRINTS | change)
    with pytest.raises(SystemExit, match=why):
        heldout.approve(*place[:2])


def test_no_approval_after_the_start(place):
    heldout.approve(*place[:2])
    start(place)
    with pytest.raises(SystemExit, match="already started"):
        heldout.approve(*place[:2])


@pytest.mark.parametrize("problem, refused", [("SEC server error after 3 tries: x", True), ("no inline data", False)])
def test_an_unfinished_download_stops_the_approval(place, problem, refused):
    rows = heldout.read(place[2]) + [entry("held-out", "One", OTHER, "year before", problem)]
    place[2].write_text(json.dumps(rows), encoding="utf-8")
    if refused:
        with pytest.raises(SystemExit, match="Run download-phase3-filings.cmd again"):
            heldout.approve(*place[:2])
    else:
        assert heldout.approve(*place[:2]) == 0


# Starting once, and continuing

def test_it_starts_once_and_then_continues(place):
    heldout.approve(*place[:2])
    first = start(place)
    assert first["commit"] == "abc1234" and first["engine"] == ENGINE and first["filings"] == FILINGS
    assert start(place) == first


def test_it_does_not_start_without_approval_or_with_a_dry_runs(place):
    with pytest.raises(SystemExit, match="hasn't been approved"):
        start(place)
    heldout.save(place[0] / heldout.APPROVED, {"approved": False, "fingerprints": PRINTS})
    with pytest.raises(SystemExit, match="only allows a dry run"):
        start(place)


@pytest.mark.parametrize("started", [False, True])
def test_any_change_since_the_approval_is_refused(place, monkeypatch, started):
    heldout.approve(*place[:2])
    if started:
        start(place)
    monkeypatch.setattr(heldout, "fingerprints", lambda: PRINTS | {"phase3/plant.py": "y"})
    with pytest.raises(SystemExit, match="changed since the approval: phase3/plant.py"):
        start(place)


def test_another_engine_or_another_list_is_refused(place):
    heldout.approve(*place[:2])
    with pytest.raises(SystemExit, match="the AI engine is"):
        start(place, engine="another@1")
    start(place)
    with pytest.raises(SystemExit, match="isn't the run that was started"):
        start(place, filings=FILINGS | {"ai": [A]})


@pytest.mark.parametrize("lost", ["the data", "the project's copy", "both records"])
def test_it_never_starts_from_the_beginning_again(place, lost):
    heldout.approve(*place[:2])
    start(place)
    heldout.save(place[1] / "plants" / f"{A}.json", {})
    if lost != "the project's copy":
        (place[1] / "run.json").unlink()
    if lost != "the data":
        (place[0] / heldout.STARTED).unlink()
    with pytest.raises(SystemExit, match="can't start again"):
        start(place)


def test_two_runners_cannot_run_together(tmp_path):
    with heldout.only_one(tmp_path / "x"):
        with pytest.raises(SystemExit, match="already running"):
            with heldout.only_one(tmp_path / "x"):
                pass
    with heldout.only_one(tmp_path / "x"):  # free again
        pass


@pytest.mark.parametrize("command, is_busy", [
    (["python", "-m", "phase3.lineup"], True), (["python", "-u", "-m", "phase3.heldout_steps", "ai", "x"], True),
    (["C:\\x\\python.exe", "C:\\x\\Scripts\\arelleCmdLine.exe", "--file"], True), (["python", "-m", "phase3.heldout", "run"], False), (None, False)])
def test_it_waits_for_leftover_processes(monkeypatch, command, is_busy):
    process = type("P", (), {"info": {"cmdline": command}})
    monkeypatch.setattr(heldout.psutil, "process_iter", lambda fields: [process])
    assert heldout.busy() is is_busy


# The order of the work, and the fingerprint

def finish(record, out, step):
    for a in heldout.expected(record, step):
        heldout.save(out / step / f"{a}.json", {"accession": a, "step": step})


def test_steps_run_one_after_another_and_finished_ones_are_skipped(tmp_path):
    record, did = {"filings": FILINGS}, []
    finish(record, tmp_path, "plants")
    heldout.work_through(record, tmp_path, lambda step, out: (did.append(step), finish(record, out, step)), lambda work, minutes: work())
    assert did == [s for s in heldout.STEPS if s != "plants"]
    assert did.index("ai") < did.index("dqc-unchanged") and not heldout.missing(record, tmp_path)


def test_corrections_are_grouped_before_any_check(tmp_path):
    steps = list(heldout.STEPS)
    assert steps[:2] == ["plants", "groups"] and heldout.STEPS["groups"] == "corrected"
    record = {"filings": FILINGS, "dry_run": True}
    heldout.save(tmp_path / "run.json", record)
    finish(record, tmp_path, "plants")
    for step in steps[2:]:
        with pytest.raises(SystemExit, match="correction's group"):
            heldout_steps.main(step, tmp_path)


def test_a_paused_step_waits_and_a_failed_one_stops(monkeypatch, tmp_path):
    codes = [heldout.PAUSED, 1, 0]
    monkeypatch.setattr(heldout.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": codes.pop(0)}))
    with pytest.raises(turns.Yield):
        heldout.in_own_process("ai", tmp_path)
    with pytest.raises(SystemExit, match="STOPPED in ai"):
        heldout.in_own_process("ai", tmp_path)
    assert heldout.in_own_process("ai", tmp_path) == 0


def test_the_fingerprint_needs_every_result_and_notices_a_change(place):
    heldout.approve(*place[:2])
    record, (records, out, _) = start(place), place
    for step in list(heldout.STEPS)[:-1]:
        finish(record, out, step)
    with pytest.raises(SystemExit, match=f"2 results are missing, such as dqc-planted/{A}"):
        heldout.seal(record, out, records)
    finish(record, out, "dqc-planted")
    sealed = heldout.seal(record, out, records)
    assert len(sealed["files"]) == 1 + 2 + 1 + 3 * 3 + 1 + 2 + 1 + 2
    assert heldout.seal(record, out, records) == sealed
    heldout.save(out / "ai" / f"{B}.json", {"changed": True})
    with pytest.raises(SystemExit, match="no longer match"):
        heldout.seal(record, out, records)


# The steps

def planted_line(now=lambda kind: "120", statement="balance"):
    return [plant.Plant(A, statement, "us-gaap_Assets", "Assets", "f-1", k, "100", now(k), "1") for k in plant.KINDS]


@pytest.mark.parametrize("unchanged, wanted, used", [
    ((), ("5%", "20%"), ["5%", "20%"]), (("0.5%",), ("0.5%", "1%"), ["1%", "5%"]), (("1%",), ("0.5%", "1%"), ["0.5%", "5%"]),
    (("wrong year",), ("wrong sign", "wrong year"), ["wrong sign", "0.5%"]), (("wrong year",), ("wrong year", "0.5%"), ["0.5%", "1%"]),
    (tuple(k for k in plant.KINDS if k != "5%"), ("0.5%", "1%"), ["5%"])])
def test_a_kind_that_changed_nothing_is_replaced_by_the_next(unchanged, wanted, used):
    picks = heldout_steps.two_errors(planted_line(lambda k: "" if k in unchanged else "120"), wanted)
    assert [p.kind for _, p in picks] == used


def test_the_dqc_copies_continue_after_a_pause(tmp_path, monkeypatch):
    plants = planted_line(lambda k: "" if k == "1%" else "120")
    elsewhere = planted_line(statement="income") + [plant.Plant(A, "balance", "c", "l", "f-2", plant.PRIOR, "1", "2", "")]
    heldout.save(tmp_path / "plants" / f"{A}.json", {"plants": [asdict(p) for p in elsewhere + plants], "dqc_statement": "balance"})
    company, ran = {"set": "held-out", "company": "One", "10-K": {"accession": A}}, []

    def rules_on(record, company, p, only):
        if len(ran) == 3 and "pause" not in ran:
            ran.append("pause")
            raise turns.Yield("the forecast")
        ran.append(p.kind)
        assert only
        return {"plant": asdict(p), "findings": [], "seconds": 1}
    monkeypatch.setattr(heldout_steps, "rules_on", rules_on)
    with pytest.raises(turns.Yield):
        heldout_steps.dqc_filing({}, tmp_path, "dqc-planted", company)
    assert not (tmp_path / "dqc-planted" / f"{A}.json").exists()
    heldout_steps.dqc_filing({}, tmp_path, "dqc-planted", company)
    copies = heldout.read(tmp_path / "dqc-planted" / f"{A}.json")["copies"]
    assert [c["plant"]["kind"] for c in copies] == list(plant.KINDS) and copies[1]["nothing_planted"]
    assert [r for r in ran if r != "pause"] == [k for k in plant.KINDS if k != "1%"]  # none ran twice


def test_dqc_starts_with_the_same_ordering_every_time(monkeypatch):
    monkeypatch.setenv("PYTHONHASHSEED", "random")
    heldout_steps.same_order()
    show = [sys.executable, "-c", "print(list({'a', 'b', 'c', 'd', 'e', 'f'}))"]
    assert len({subprocess.run(show, capture_output=True, check=True).stdout for _ in range(3)}) == 1


@pytest.mark.parametrize("wrong", [{"engine": "another@1"}, {"model": "another"}, {"thinking_limit": 1}, {"prompt_sha256": "x"}, {}])
def test_only_the_locked_ai_setup_runs(monkeypatch, wrong):
    setup = heldout.read(heldout.HERE / "ai-setup.json") | wrong
    monkeypatch.setattr(heldout, "read", lambda path: setup)
    monkeypatch.setattr(turns, "engine", lambda: ENGINE)
    if not wrong:
        assert heldout_steps.locked_setup({"dry_run": False})["locked_mode"] == "thinking"
        return
    with pytest.raises(SystemExit, match=next(iter(wrong))):
        heldout_steps.locked_setup({"dry_run": False})


def test_a_filing_that_cannot_be_read_is_saved_as_an_error_but_a_computer_problem_is_not(monkeypatch, tmp_path):
    company = {"set": "held-out", "company": "One", "10-K": {"accession": A}}
    monkeypatch.setattr(heldout_steps, "reader", lambda record: None)

    def fail(e):
        def reports(*_):
            raise e
        monkeypatch.setattr(heldout_steps, "reports", reports)
    fail(ValueError("odd filing"))
    assert heldout_steps.check({}, tmp_path, company)["error"] == "ValueError: odd filing"
    assert heldout_steps.draw({}, tmp_path, company)["plants"] == []
    for e in (OSError("disk full"), MemoryError(), turns.Yield("the forecast")):
        fail(e)
        with pytest.raises(type(e)):
            heldout_steps.check({}, tmp_path, company)


def test_nothing_runs_before_every_planted_error_is_saved(tmp_path, monkeypatch):
    heldout.save(tmp_path / "run.json", {"filings": FILINGS, "dry_run": False})
    heldout.save(tmp_path / "plants" / f"{A}.json", {})
    monkeypatch.setattr(frozen, "prepare", lambda tag: None)
    monkeypatch.setattr(frozen, "FOLDER", frozen.FOLDER)
    with pytest.raises(SystemExit, match="every planted error"):
        heldout_steps.main("checks-v3", tmp_path)


@pytest.mark.parametrize("problem, loaded, stops", [("couldn't run: 404", False, True), ("couldn't run: the statements are too long", True, False), ("no readable answer", False, False)])
def test_a_lost_model_is_not_saved_as_an_answer(tmp_path, monkeypatch, problem, loaded, stops):
    from phase3 import ai_retry
    company, out = {"set": "held-out", "company": "One", "10-K": {"accession": A}}, tmp_path
    heldout.save(out / "plants" / f"{A}.json", {"plants": [], "dqc_statement": ""})
    monkeypatch.setattr(heldout_steps, "give_way", lambda record: None)
    monkeypatch.setattr(heldout_steps, "reader", lambda record: None)
    monkeypatch.setattr(heldout_steps, "reports", lambda *a: (None, None))
    monkeypatch.setattr(ai_retry, "compact", lambda report: ("text", {}))
    monkeypatch.setattr(ai_retry, "ask", lambda *a: {"line": "", "problem": problem})
    monkeypatch.setattr(turns, "loaded", lambda: [{"identifier": "m"}] if loaded else [])

    def work():
        return heldout_steps.ask_about({"dry_run": False}, out, company, ("5%", "20%"), "m", {"locked_mode": "thinking", "engine": ENGINE})
    if stops:
        with pytest.raises(turns.Yield):
            work()
    else:
        assert work()["unchanged"]["problem"] == problem
    assert (out / "ai" / f"{A}.json").exists() is not stops


# What the run relies on

def test_the_committed_lists_have_the_planned_sizes():
    def column(name, part):
        with open(heldout.HERE / name, encoding="utf-8") as f:
            return {r["accession"] for r in csv.DictReader(f) if r["set"] == part}
    main = column("companies.csv", "held-out")
    assert {"main": len(main), "corrected": len(column("corrected.csv", "held-out")), "ai": len(heldout.ai_list())} == heldout.SIZES
    assert {r["accession"] for r in heldout.ai_list()} <= main and len(number_rules()) == 36


def test_every_dqc_edition_is_there_and_fingerprinted():
    found = heldout.fingerprints()
    editions = [k for k in found if k.startswith("data/tools/")]
    assert len(editions) == 3 * len(heldout.DQC_YEARS) and not heldout.problems(found)


def test_every_module_the_run_uses_is_fingerprinted_and_the_checks_load_late():
    code = ("import sys, phase3.heldout_steps; early = 'auditor' in sys.modules\n"
            "from phase3 import ai, ai_heldout, ai_retry, dqc_tune, heldout_files, plant, tune\n"
            "print(early, *sorted(m.split('.')[1] for m in sys.modules if m.startswith('phase3.')))")
    early, *used = subprocess.run([sys.executable, "-c", code], cwd=heldout.ROOT, capture_output=True, text=True, check=True).stdout.split()
    assert early == "False" and set(used) <= set(heldout.CODE)


def test_a_dry_run_gives_the_saved_tuning_results(tmp_path, capfd):
    """The whole run in its own processes, with the tagged checks. A second call only confirms the fingerprint."""
    chosen = ("0001682852-24-000015", "0001213900-23-077437")
    assert heldout.dry(tmp_path, chosen) == 0
    out = capfd.readouterr().out
    assert "DIFFERENT" not in out and out.count("same") == 7 and "8 of 8 saved plants, 22 drawn" in out
    assert heldout.dry(tmp_path, chosen) == 0
    assert "The results match their fingerprint" in capfd.readouterr().out
    assert not (heldout.HERE / heldout.STARTED).exists() or not heldout.read(heldout.HERE / heldout.STARTED)["dry_run"]


def test_a_dry_run_never_writes_in_the_project():
    with pytest.raises(SystemExit, match="outside the project"):
        heldout.dry(heldout.ROOT / "data" / "x")
