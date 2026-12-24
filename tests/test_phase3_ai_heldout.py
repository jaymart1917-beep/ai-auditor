"""The written rule for how many held-out filings the AI gets, on made-up companies."""
from collections import Counter

from phase3 import ai_heldout, plant


def row(s):
    return {"unchanged": {"seconds": s}, "planted": {"seconds": s}}


def companies(groups=36, each=3):
    return [{"industry": f"i{g // 3}", "filled_group": f"s{g % 3}", "accession": f"{g}-{n}"} for g in range(groups) for n in range(each)]


def test_the_slower_of_the_two_averages_is_used():
    assert ai_heldout.seconds([row(100)] * 11 + [row(200)] * 3) == 200
    assert ai_heldout.seconds([row(200)] * 11 + [row(100)] * 3) > 170


def test_all_filings_run_when_they_fit_in_one_night():
    assert ai_heldout.how_many(25) == 108
    assert ai_heldout.how_many(8 * 3600 / 324) == 108


def test_otherwise_as_many_as_fit():
    n = ai_heldout.how_many(200)
    assert n == 48 and n * 3 * 200 <= 8 * 3600 < (n + 1) * 3 * 200


def test_every_group_gives_one_before_any_gives_two():
    order = ai_heldout.in_order(companies())
    for n in (36, 48, 72, 100):
        count = Counter((c["industry"], c["filled_group"]) for c in order[:n])
        assert max(count.values()) - (min(count.values()) if len(count) == 36 else 0) <= 1


def test_the_order_does_not_depend_on_the_list_order():
    assert ai_heldout.in_order(companies()) == ai_heldout.in_order(companies()[::-1])


def test_kinds_are_balanced():
    count = Counter(k for n in range(48) for k in ai_heldout.kinds(n))
    assert set(count) == set(plant.KINDS) and max(count.values()) - min(count.values()) <= 1
