"""Handing flags out and collecting labels: nothing is lost, split, doubled or shown to the wrong round."""
import pytest

from phase3 import judge_packets as packets
from phase3.heldout_judge import NOT_FOUND

SHEET = [dict.fromkeys(packets.KEEP, "") | {"id": str(n), "company": f"C{n % 5}"} for n in range(23)]
BLANK = [{"id": r["id"], "company": r["company"], "label": "", "reason": ""} for r in SHEET]
BLANK[7] |= {"label": "can't tell", "reason": NOT_FOUND}
NOTES = [{"company": f"C{n % 6}", "filing": "this filing", "words": "restated", "flags": "", "matches": "", "quote": f"q{n}", "link": ""} for n in range(30)]


def test_every_flag_is_handed_out_once_with_its_whole_company():
    for seed in ("round 1", "round 2"):
        made = packets.split(SHEET, BLANK, NOTES, 3, seed)
        ids = [f["id"] for p in made for c in p["companies"] for f in c["flags"]]
        names = [c["company"] for p in made for c in p["companies"]]
        assert sorted(ids) == sorted(r["id"] for r in SHEET if r["id"] != "7") and len(names) == len(set(names)) == 5
        assert all(len(c["hits"]) == 5 for p in made for c in p["companies"]) and "label" not in str(made)


def answers(skip=()):
    return [{"id": r["id"], "label": "real", "reason": "a  b"} for r in BLANK if r["reason"] != NOT_FOUND and r["id"] not in skip]


def test_the_answers_fill_the_round():
    out = packets.collect(BLANK, answers())
    assert [r["id"] for r in out] == [r["id"] for r in BLANK] and out[7]["reason"] == NOT_FOUND and out[0] == BLANK[0] | {"label": "real", "reason": "a b"}


def test_the_search_says_when_it_leaves_results_out():
    texts = [(f"restated {n}", "") for n in range(5)] + [("restated 1", ""), ("nothing", "")]
    assert len(packets.find(texts, "restated", 5)) == 5
    assert packets.find(texts, "restated", 3)[-1].startswith("NOT COMPLETE: 2 more")


@pytest.mark.parametrize("wrong", [answers(skip=("3",)), [*answers(), answers()[0]], [*answers(), {"id": "7", "label": "real", "reason": "x"}],
                                   [*answers(skip=("3",)), {"id": "3", "label": "fine", "reason": "x"}], [*answers(skip=("3",)), {"id": "3", "label": "real", "reason": " "}]])
def test_missing_double_extra_or_unknown_answers_are_refused(wrong):
    with pytest.raises(SystemExit, match="REFUSED"):
        packets.collect(BLANK, wrong)
