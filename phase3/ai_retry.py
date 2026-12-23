"""The AI-only version's one retry on TUNING filings, and the setup it locks (PHASE3.md, "The AI's one retry").

    python -m phase3.ai_retry

Two modes with the same compact table and the same short answer. The better one by the rule below is locked, whatever it scores.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from collections import Counter

import requests

from auditor.statements import Report, load

from . import plant, turns
from .ai import LETTERS, OUT, Answer, as_text, judge, unit_of
from .choose import HERE
from .tune import TuningOnly, filing, saved_plants, tuning

URL = "http://localhost:1234/v1/completions"  # the plain endpoint, because the thinking has to be ended after its limit
FILE, LOCKED = OUT / "retry.json", HERE / "ai-setup.json"
THINK = 3000  # tokens. The first try's thinking used 4,000 without finishing
MODES = ("quick", "thinking")
FILINGS = 14  # two of each kind of error
TIMED = {"Fortitude Gold Corp", "NORTHERN OIL & GAS, INC.", "Playboy, Inc.", "Athene Holding Ltd."}  # used in the first try
ASK = """One company's balance sheet (B), income statement (I) and cash flow statement (C){unit}.
Each row: code label | this year | last year. A dash means no number.

{table}

At most one number in the "this year" column is wrong. Often none is.
Look for a total that its lines don't add up to, or the same item with different numbers in two statements. Last year is only for comparison; \
don't check its sums. Do each sum once and don't repeat it. A gap of 1 or 2 is rounding.
Answer with only the code of the wrong line, such as B12, or NONE."""
UNITS = {1: "", 1000: ", in thousands", 1_000_000: ", in millions"}
STOP_THINKING = "\n\nI have to answer now with what I have found.\n</think>\n\n"


def compact(report: Report) -> tuple[str, dict[str, tuple]]:
    """Only lines with a number, one short row each, with the same line codes as before."""
    unit, codes, out = unit_of(report), as_text(report)[1], []

    def show(row, i):
        fact = row.cells[i] if i < len(row.cells) else None
        if fact is None:
            return "-"
        value = -fact.value if row.negate else fact.value
        return f"{(value / unit if fact.unit in ('USD', 'shares') else value).normalize():f}"

    for st in report.statements:
        for n, row in enumerate(st.rows, 1):
            if not row.is_heading and any(row.cells[:2]):
                out.append(f"{LETTERS[st.kind]}{n} {row.label[:60].strip()} | {show(row, 0)} | {show(row, 1)}")
    return ASK.format(unit=UNITS[int(unit)], table="\n".join(out)), codes


def read(text: str) -> Answer:
    """The first code or NONE in the answer."""
    found = re.search(r"\b([BIC]\d+|NONE)\b", text.upper())
    return Answer("", "", "no readable answer") if not found else Answer("" if found[1] == "NONE" else found[1], "")


def complete(name: str, prompt: str, limit: int, stop: list[str]) -> tuple[str, dict]:
    r = requests.post(URL, json={"model": name, "prompt": prompt, "max_tokens": limit, "temperature": 0, "seed": 1, "stop": stop}, timeout=1200)
    r.raise_for_status()
    d = r.json()
    return d["choices"][0]["text"], d["usage"]


def ask(name: str, text: str, mode: str) -> dict:
    started, start = time.time(), f"<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n<think>\n"
    out = {"thought_tokens": 0, "cut_off": False, "thoughts": ""}
    try:
        used = complete(name, start, 1, [])[1]["prompt_tokens"]
        room = turns.CONTEXT - used - 60
        if room < (500 if mode == "thinking" else 0):
            raise ValueError("the statements are too long")
        if mode == "thinking":
            limit = min(THINK, room)
            thoughts, usage = complete(name, start, limit, ["</think>"])
            out |= {"thought_tokens": usage["completion_tokens"], "cut_off": usage["completion_tokens"] >= limit, "thoughts": thoughts}
            start += thoughts.rstrip() + (STOP_THINKING if out["cut_off"] else "\n</think>\n\n")
        else:
            start += "\n</think>\n\n"
        said = complete(name, start, 12, ["<|im_end|>"])[0]
        answer = read(said)
    except (requests.HTTPError, ValueError) as e:
        used, said, answer = 0, "", Answer("", "", f"couldn't run: {e}")
    return out | {"seconds": round(time.time() - started, 1), "prompt_tokens": used, "said": said.strip(), "line": answer.line, "problem": answer.problem}


def chosen(companies: list[dict], plants_of) -> list[tuple[dict, plant.Plant]]:
    """Tuning filings in hash order, taking the 7 kinds of error in turn, without the four used in the first try."""
    order = sorted((c for c in companies if c["set"] == "tuning" and c["company"] not in TIMED),
                   key=lambda c: hashlib.sha256(f"{plant.SEED}:ai-retry:{c['10-K']['accession']}".encode()).hexdigest())
    out = []
    for c in order:
        kind = plant.KINDS[len(out) % len(plant.KINDS)]
        if len(out) < FILINGS and (p := next((p for p in plants_of(c["10-K"]["accession"]) if p.kind == kind and p.now), None)):
            out.append((c, p))
    return out


def score(rows: list[dict]) -> dict:
    """Caught and false alarms. Couldn't check is its own number and counts as not caught."""
    c = Counter(r["result"] for r in rows)
    calls = [r[k] for r in rows for k in ("unchanged", "planted")]
    return {"filings": len(rows), "caught": c[plant.CAUGHT], "missed": c[plant.MISSED], "couldnt_check": c[plant.CANT],
            "false_alarms": sum(bool(r["unchanged"]["line"]) for r in rows),
            "answered": sum(not a["problem"] for a in calls), "calls": len(calls), "cut_off": sum(a["cut_off"] for a in calls),
            "seconds": [min(a["seconds"] for a in calls), round(sum(a["seconds"] for a in calls) / len(calls), 1), max(a["seconds"] for a in calls)]}


def better(scores: dict[str, dict]) -> str:
    """Most (errors caught minus false alarms), then fewer false alarms, then the faster one."""
    return min(scores, key=lambda m: (scores[m]["false_alarms"] - scores[m]["caught"], scores[m]["false_alarms"], scores[m]["seconds"][1]))


def main() -> int:
    if LOCKED.exists():
        print("The AI setup is already locked:", LOCKED.name)
        return 0
    edgar, engine = TuningOnly(), turns.engine()
    old = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    rows = old["rows"] if old.get("engine") == engine else []
    done = {(r["company"], r["mode"]) for r in rows}
    print("engine:", engine, "| already done:", len(done), flush=True)
    todo = chosen(tuning(), saved_plants)
    with turns.model() as name:
        for mode in MODES:
            for c, p in todo:
                if (c["company"], mode) in done:
                    continue
                turns.check()
                report = load(edgar, filing(edgar, c["10-K"]))
                text, codes = compact(report)
                before = ask(name, text, mode)
                with plant.planted(report, p):
                    after = ask(name, compact(report)[0], mode)
                turns.check()  # another program may have slowed these two down, so they aren't kept
                rows.append({"company": c["company"], "mode": mode, "kind": p.kind, "changed": p.label, "concept": p.concept,
                             "unchanged": before, "planted": after, "result": judge(report, p, codes, before, after)})
                FILE.write_text(json.dumps({"engine": engine, "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
                print(f"{mode:8} {c['company'][:28]:28} {p.kind:14} unchanged: {before['line'] or before['problem'] or 'NONE':5} "
                      f"{before['seconds']:6} s | planted: {after['line'] or after['problem'] or 'NONE':5} {after['seconds']:6} s  {rows[-1]['result']}", flush=True)
    scores = {m: score([r for r in rows if r["mode"] == m]) for m in MODES}
    LOCKED.write_text(json.dumps({"locked_mode": better(scores), "scores": scores, "engine": engine, "model": turns.MODEL, "context": turns.CONTEXT,
                                  "thinking_limit": THINK, "temperature": 0, "prompt": ASK, "prompt_sha256": hashlib.sha256(ASK.encode()).hexdigest()},
                                 indent=1), encoding="utf-8")
    print(json.dumps(scores), "\nlocked:", better(scores), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(turns.until_done(main))
    except turns.Yield as e:
        sys.exit(f"Stopped: {e}")
