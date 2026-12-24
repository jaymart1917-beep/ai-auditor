"""The AI and DQC tuning runners: taking turns, reading answers, marking them, and planting errors in DQC copies."""
import re
from datetime import datetime
from decimal import Decimal

import pytest

from auditor import dqc
from phase3 import ai, ai_retry, dqc_score, dqc_tune, lineup, turns


@pytest.mark.parametrize("hour, minute, stop", [(8, 29, False), (8, 30, True), (9, 0, True), (9, 29, True), (9, 30, False)])
def test_nothing_runs_around_the_forecast_start(hour, minute, stop):
    assert turns.near_nine(datetime(2026, 12, 24, hour, minute)) is stop


def test_nothing_starts_while_the_forecast_runs(monkeypatch):
    monkeypatch.setattr(turns, "near_nine", lambda now=None: False)
    monkeypatch.setattr(turns, "forecast_running", lambda: True)
    monkeypatch.setattr(turns, "forecaster_in_use", lambda: False)
    with pytest.raises(turns.Yield):
        turns.check()


def test_another_programs_model_is_left_alone(monkeypatch):
    monkeypatch.setattr(turns, "check", lambda: None)
    monkeypatch.setattr(turns, "loaded", lambda: [{"identifier": "qwen/qwen3-8b"}])
    monkeypatch.setattr(turns, "lms", lambda *a, **k: pytest.fail("nothing may be loaded or unloaded"))
    with pytest.raises(turns.Yield):
        with turns.model():
            pass


@pytest.mark.parametrize("text, line, problem", [
    ('{"wrong": true, "line": "B12", "reason": "x"}', "B12", False),
    ('<think>{"wrong": true, "line": "B1"}</think>{"wrong": false, "line": "", "reason": ""}', "", False),
    ('{"wrong": false, "line": "B12", "reason": "fine"}', "", False),
    ('{"wrong": true, "line": "", "reason": "x"}', "", True),
    ("<think>never finished", "", True),
    ("Looks fine to me", "", True),
])
def test_reading_the_answer(text, line, problem):
    answer = ai.read(text)
    assert (answer.line, bool(answer.problem)) == (line, problem)


def test_an_answer_cut_off_says_so(monkeypatch):
    class Reply:
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: {"choices": [{"message": {"content": "<think>still adding"}, "finish_reason": "length"}]})
    monkeypatch.setattr(ai.requests, "post", lambda *a, **k: Reply)
    assert ai.ask("m", "text", "thinking")["problem"] == "ran out of room"


XML = b'<x><us-gaap:Assets contextRef="c" id="f-1" unitRef="usd">100</us-gaap:Assets><us-gaap:Cash id="f-10">100</us-gaap:Cash></x>'


def test_only_the_chosen_number_changes():
    changed = dqc_tune.with_error(XML, "f-1", "100", "120")
    assert changed == XML.replace(b'"usd">100<', b'"usd">120<')


@pytest.mark.parametrize("fact_id, was", [("f-2", "100"), ("f-1", "99")])
def test_a_number_that_cannot_be_found_stops_the_copy(fact_id, was):
    with pytest.raises(ValueError):
        dqc_tune.with_error(XML, fact_id, was, "120")


def test_the_copies_are_40_different_filings_with_a_real_change():
    copies = dqc_tune.chosen_copies()
    assert len({p.accession for p in copies}) == len(copies) == 40
    assert all(p.now for p in copies)


def test_a_year_without_rules_is_reported_not_guessed(tmp_path):
    with pytest.raises(dqc.CouldNotRun, match="no 2022 edition"):
        dqc.run(tmp_path / "x_htm.xml", 2022)


@pytest.mark.parametrize("name, wanted", [("DQC.US.0015", True), ("DQC.US.0004.16", True), ("DQC.US.00184.10164", True),
                                          ("DQC.US.0234.10930", False), ("DQC.US.0041.73", False)])
def test_only_number_comparing_rules_are_picked(name, wanted):
    assert bool(re.match(dqc_tune.number_pattern(), name)) is wanted


MESSAGE = "The value of the concept Assets with a value of 1,200 should be the sum. The sum is 1,100."


@pytest.mark.parametrize("concept, value, found", [("us-gaap_Assets", 1200, True), ("us-gaap_Assets", 1201, False),
                                                   ("us-gaap_AssetsNet", 1200, False), ("us-gaap_Assets", -1200, False)])
def test_a_dqc_message_must_name_the_line_and_its_number(concept, value, found):
    assert dqc_score.names(MESSAGE, concept, Decimal(value)) is found


def test_findings_already_in_the_unchanged_filing_do_not_count():
    old = {"rule": "DQC.US.0118.1", "message": "Assets 5 - a_htm.xml 12"}
    again = {"rule": "DQC.US.0118.1", "message": "Assets 5 - a_htm.xml 99"}
    new = {"rule": "DQC.US.0118.1", "message": "Assets 6 - a_htm.xml 12"}
    assert dqc_score.new_findings([old], [again, new]) == [new]


@pytest.mark.parametrize("command, busy", [([r"C:\Scripts\ai-forecaster\.venv\Scripts\python.exe", "speed.py"], True),
                                           ([r"C:\Scripts\ai-auditor\.venv\Scripts\python.exe", "-m"], False)])
def test_any_program_of_the_forecaster_counts(monkeypatch, command, busy):
    program = type("P", (), {"info": {"exe": command[0], "cmdline": command}})()
    monkeypatch.setattr(turns.psutil, "process_iter", lambda fields: [program])
    assert turns.forecaster_in_use() is busy


def test_a_run_stopped_by_other_programs_is_tried_again(monkeypatch):
    monkeypatch.setattr(turns, "check", lambda: None)
    monkeypatch.setattr(dqc_tune, "room_needed", lambda now, needs: 0)
    tries = []

    def run(works_on):
        tries.append(1)
        if len(tries) < works_on:
            raise dqc.LowMemory("low")
        return "done"

    assert dqc_tune.when_there_is_room(lambda: run(2)) == "done"
    tries.clear()
    with pytest.raises(turns.Yield):  # stops the batch and saves nothing for this filing
        dqc_tune.when_there_is_room(lambda: run(9))
    assert len(tries) == 3


def test_a_run_that_is_still_growing_keeps_its_share_of_the_memory(monkeypatch):
    run = lambda done: type("Run", (), {"done": lambda self: done})()
    monkeypatch.setattr(dqc_tune, "recent", [(100, run(False), 5), (100, run(True), 7), (100 - dqc_tune.SETTLE, run(False), 9)])
    assert dqc_tune.room_needed(101, 3) == dqc.KEEP_FREE + 3 + 5  # not the finished run, nor the one that has its memory already
    assert dqc_tune.room_needed(100 + dqc_tune.SETTLE, 3) == dqc.KEEP_FREE + 3


def test_the_engine_in_use_is_recorded(monkeypatch):
    monkeypatch.setattr(turns, "lms", lambda *a: "LLM ENGINE  SELECTED\nvulkan@2.90.0   ✓   GGUF\nvulkan@2.89.0       GGUF")
    assert turns.engine() == "vulkan@2.90.0"


@pytest.mark.parametrize("already_on, commands", [(True, []), (False, [("server", "start"), ("server", "stop")])])
def test_the_server_is_only_stopped_if_this_started_it(monkeypatch, already_on, commands):
    seen, on = [], [already_on]
    monkeypatch.setattr(turns, "server_on", lambda: on[0])
    monkeypatch.setattr(turns, "lms", lambda *a: (seen.append(a), on.__setitem__(0, a[-1] == "start")))
    with turns.server():
        assert on[0]
    assert seen == commands


def test_interrupted_work_waits_and_continues(monkeypatch):
    waits, tries = [], []
    monkeypatch.setattr(turns, "wait", waits.append)

    def work():
        tries.append(1)
        if len(tries) < 3:
            raise turns.Yield("busy")
        return 0

    assert turns.until_done(work) == 0
    assert len(waits) == len(tries) == 3


def test_the_lineup_runs_the_ai_first_and_finishes_a_paused_dqc_step(monkeypatch):
    did, paused = [], iter([2, 0, 0, 0, 0])
    monkeypatch.setattr(turns, "wait", lambda minutes: did.append("wait"))
    monkeypatch.setattr(ai_retry, "main", lambda: did.append("ai") or 0)
    monkeypatch.setattr(dqc_tune, "main", lambda what: did.append(what) or next(paused))
    monkeypatch.setattr(dqc_score, "main", lambda: did.append("score") or 0)
    assert lineup.main() == 0
    assert [d for d in did if d != "wait"] == ["ai", "unchanged", "unchanged", "copies", "numbers", "corrected", "score"]
    assert did.count("wait") == 6  # it waits for a free PC before every try
