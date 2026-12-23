"""What is fixed before the held-out run: frozen checks, the AI's retry, and how false alarms are counted."""
import json

import pytest

from phase3 import ai_retry, false_alarms, frozen, plant
from phase3.false_alarms import CANT_TELL, OURS, REAL


@pytest.mark.parametrize("said, line, problem", [("B12", "B12", ""), (" none.", "", ""), ("The answer is I4", "I4", ""), ("I", "", "no readable answer"),
                                                 ("", "", "no readable answer")])
def test_reading_the_short_answer(said, line, problem):
    answer = ai_retry.read(said)
    assert (answer.line, answer.problem) == (line, problem)


@pytest.fixture
def replies(monkeypatch):
    """A model that thinks for as long as it may, then answers B2."""
    asked = []

    def complete(name, prompt, limit, stop):
        asked.append((prompt, limit))
        if limit == 1:
            return "", {"prompt_tokens": size[0], "completion_tokens": 1}
        return ("B2", {"completion_tokens": 2}) if limit == 12 else ("adding", {"completion_tokens": min(limit, thinks[0])})
    size, thinks = [2000], [99999]
    monkeypatch.setattr(ai_retry, "complete", complete)
    return asked, size, thinks


def test_thinking_that_runs_out_still_has_to_answer(replies):
    asked, _, _ = replies
    out = ai_retry.ask("m", "text", "thinking")
    assert (out["line"], out["cut_off"], out["thought_tokens"]) == ("B2", True, ai_retry.THINK)
    assert asked[-1][0].endswith("adding" + ai_retry.STOP_THINKING)


def test_thinking_that_finishes_is_not_cut_off(replies):
    replies[2][0] = 700
    out = ai_retry.ask("m", "text", "thinking")
    assert (out["line"], out["cut_off"]) == ("B2", False)


def test_thinking_gets_only_the_room_that_is_left(replies):
    replies[1][0] = 6000
    assert ai_retry.ask("m", "text", "thinking")["thought_tokens"] == 8192 - 6000 - 60


def test_a_filing_that_is_too_long_is_couldnt_check(replies):
    replies[1][0] = 8190
    assert "too long" in ai_retry.ask("m", "text", "quick")["problem"]


def test_quick_does_not_think(replies):
    ai_retry.ask("m", "text", "quick")
    assert replies[0][-1][0].endswith("<think>\n\n</think>\n\n") and len(replies[0]) == 2


def scores(caught, false_alarms_, seconds):
    return {"caught": caught, "false_alarms": false_alarms_, "seconds": [0, seconds, 0]}


@pytest.mark.parametrize("quick, thinking, locked", [
    (scores(5, 5, 10), scores(3, 0, 300), "thinking"), (scores(4, 2, 10), scores(3, 1, 300), "thinking"),
    (scores(0, 0, 10), scores(0, 0, 300), "quick"), (scores(6, 1, 10), scores(5, 1, 300), "quick")])
def test_the_rule_for_the_better_setup(quick, thinking, locked):
    assert ai_retry.better({"quick": quick, "thinking": thinking}) == locked


def test_the_14_retry_filings_are_new_ones_with_two_of_each_kind():
    from phase3.tune import saved_plants, tuning
    picks = ai_retry.chosen(tuning(), saved_plants)
    assert len({c["company"] for c, _ in picks} - ai_retry.TIMED) == len(picks) == 14
    assert sorted(p.kind for _, p in picks) == sorted(plant.KINDS * 2) and all(c["set"] == "tuning" for c, _ in picks)


def test_the_tagged_checks_are_the_frozen_ones():
    lock = json.loads(frozen.LOCK.read_text(encoding="utf-8"))
    assert {t: frozen.digest(frozen.tagged(t)) for t in frozen.VERSIONS} == lock


def test_a_moved_tag_stops_the_run(monkeypatch):
    monkeypatch.setattr(frozen, "tagged", lambda tag: {"auditor/checks.py": b"changed"})
    with pytest.raises(SystemExit, match="isn't the version"):
        frozen.prepare("checks-v3")


def row(company, *flags):
    checks = {}
    for check, line in flags:
        checks.setdefault(check, []).append({"name": line, "label": "Needs review", "period": "2023", "printed": "1", "difference": "1", "parts": []})
    return {"company": company, "results": [{"check": c, "summary": "8 of 10 comparisons match", "tests": t} for c, t in checks.items()]}


def test_false_alarms_by_filing_and_by_flag():
    rows = [row("A", (2, "x"), (5, "y")), row("B", (5, "x")), row("C", (5, "x"), (5, "z")), row("D"), row("E", (3, "x"))]
    labels = {("A", "2", "x", "2023", "1"): REAL, ("A", "5", "y", "2023", "1"): OURS, ("B", "5", "x", "2023", "1"): CANT_TELL,
              ("C", "5", "x", "2023", "1"): REAL}  # nobody judged C's z or E's x, so they count as false alarms
    s = false_alarms.score(rows, labels)
    assert (s["filings"], s["flagged"], s["contradict_filings"], s["changed_only_filings"], s["false_filings"]) == (5, 4, 1, 1, 2)
    assert (s["flags"], s["contradict_flags"], s["changed_flags"], s["false_flags"], s["cant_tell_flags"]) == (6, 1, 1, 4, 1)
    assert s["filings_with_a_false_flag"] == 4


def test_two_flags_with_the_same_name_are_kept_apart():
    assert [f["number"] for f in false_alarms.flags([row("A", (2, "x"), (2, "x"))])] == [1, 2]


@pytest.mark.parametrize("check, kind", [(1, false_alarms.CONTRADICT), (2, false_alarms.CONTRADICT), (3, false_alarms.CONTRADICT),
                                         (4, false_alarms.CONTRADICT), (5, false_alarms.CHANGED)])
def test_only_last_years_filing_gives_the_weaker_type(check, kind):
    assert false_alarms.kind_of(check) == kind
