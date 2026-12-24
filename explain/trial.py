"""Tries the AI's suggestions on the TUNING filings' flagged items and saves every answer. Safe to stop and run again: it continues.

    python -m explain.trial

Only the flags already judged by hand are used (phase3/flags-tuning-each.csv), so each suggestion can be compared with the judged reason.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from collections import Counter

import requests

from auditor.checks import REVIEW, Auditor
from auditor.edgar import DATA
from auditor.statements import load
from phase3 import turns
from phase3.choose import HERE
from phase3.tune import TuningOnly, filing, tuning

from .find import Filings
from .model import SCHEMA, local_model
from .suggest import ASK, build, judge
from .words import Writer

OUT = DATA / "explain"


def judged() -> dict[tuple, dict]:
    with open(HERE / "flags-tuning-each.csv", encoding="utf-8") as f:
        return {(r["company"], int(r["check"]), r["line"], r["period"]): r for r in csv.DictReader(f)}


def items(edgar, wanted: dict, done: set):
    """Each flagged item that isn't done yet, with its filings. A company with nothing left is never opened."""
    names = {k[0] for k in wanted if k not in done}
    for c in tuning():
        if c["set"] != "tuning" or c["company"] not in names:
            continue
        prior = c.get("year before", {})
        report = load(edgar, filing(edgar, c["10-K"]))
        last_year = load(edgar, filing(edgar, prior)) if prior.get("accession") and not prior["problem"] else None
        filings = Filings(report, last_year)
        for r in Auditor(report, last_year).run():
            for t in r.tests:
                key = (c["company"], r.number, t.name, str(t.period.end) if t.period else "")
                if t.label == REVIEW and key in wanted and key not in done:
                    done.add(key)
                    yield key, t, Writer(report, last_year, r.number, t, filings.has).brief(), filings


def one(key: tuple, test, finding: str, filings: Filings, ask, by_hand: dict) -> dict:
    prompt, shown = build(finding, filings.candidates(test))
    started, said, problem = time.time(), "", ""
    try:
        said = ask(prompt) if shown else ""
    except (requests.HTTPError, requests.Timeout) as e:  # this item's own failure. If LM Studio is gone, the run stops instead
        problem = f"couldn't run: {type(e).__name__}"
    seconds = round(time.time() - started, 1)
    found = judge(said, shown, finding, filings.has) if shown and not problem else None
    problem = problem or (found.problem if found else "")
    chosen = found.chosen if found else []
    return dict(zip(("company", "check", "test", "period"), key)) | {
        "judged": by_hand["label"], "judged_reason": by_hand["reason"], "finding": finding,
        "passages": [{"text": c.text, "url": c.url, "filing": c.filing, "verified": filings.has(c.text)} for c in shown],
        "said": said, "chosen": [shown.index(c) + 1 for c in chosen], "reason": found.reason if found else "",
        "quotes_verified": all(filings.has(c.text) for c in chosen) if chosen else None, "problem": problem, "seconds": seconds,
        "result": "no passages to read" if not shown else "not used" if problem else "suggested a reason" if chosen else "found no reason"}


def counts(rows: list[dict], total: int) -> list[str]:
    asked = [r for r in rows if r["passages"]]
    lines = [f"{len(rows)} of {total} flagged items done, in {len({r['company'] for r in rows})} tuning filings"]
    lines += [f"  {n:3} {k}" for k, n in Counter(r["result"] for r in rows).most_common()]
    lines += [f"      {n:3} {k}" for k, n in Counter(r["problem"] for r in rows if r["problem"]).most_common()]
    chosen = [r for r in rows if r["chosen"]]
    lines.append(f"  quotes shown and found word for word: {sum(bool(r['quotes_verified']) for r in chosen)} of {len(chosen)} items")
    lines.append(f"  passages offered: {sum(len(r['passages']) for r in rows)}, of which {sum(not p['verified'] for r in rows for p in r['passages'])} weren't found on a page")
    for label in sorted({r["judged"] for r in rows}):
        mine = [r for r in rows if r["judged"] == label]
        lines.append(f"  judged {label}: a reason was suggested for {sum(bool(r['chosen']) for r in mine)} of {len(mine)}")
    if asked:
        lines.append(f"  seconds an item: {sum(r['seconds'] for r in asked) / len(asked):.1f} on average, {max(r['seconds'] for r in asked)} at most")
    return lines + ["Whether a suggested reason is right still has to be judged by reading it."]


def main(model=local_model) -> int:
    engine, wanted = turns.engine(), judged()
    setup = hashlib.sha256((ASK + json.dumps(SCHEMA) + engine).encode()).hexdigest()[:8]
    file = OUT / f"trial-{setup}.json"  # another prompt or engine gets its own file, so answers are never mixed
    rows = json.loads(file.read_text(encoding="utf-8"))["rows"] if file.exists() else []
    done = {(r["company"], r["check"], r["test"], r["period"]) for r in rows}
    if set(wanted) - done:
        with model() as ask:
            for key, test, finding, filings in items(TuningOnly(), wanted, done):
                rows.append(one(key, test, finding, filings, ask, wanted[key]))
                file.parent.mkdir(parents=True, exist_ok=True)
                part = file.with_suffix(".part")  # swapped in whole, so stopping halfway can't spoil the saved answers
                part.write_text(json.dumps({"engine": engine, "model": turns.MODEL, "prompt": ASK, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
                part.replace(file)
                print(f"{key[0][:24]:24} {key[2][:50]:50} {rows[-1]['seconds']:6} s  {rows[-1]['result']}", flush=True)
    print("\n".join(counts(rows, len(wanted))), "\nsaved in", file)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(turns.until_done(main))
    except turns.Yield as e:
        sys.exit(f"Stopped: {e}")
