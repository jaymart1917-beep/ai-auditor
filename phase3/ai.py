"""The AI-only version: the model reads the three statements as text and names the line that is wrong, if any.

    python -m phase3.ai time      a few tuning filings, to estimate how long the real run takes

Code marks the answer. Nothing the model says changes any check's result.
"""
from __future__ import annotations

import json
import re
import sys
import time
from dataclasses import dataclass
from decimal import Decimal

import requests

from auditor.checks import Auditor
from auditor.edgar import DATA
from auditor.statements import NAMES, Report, load

from . import plant, turns
from .tune import TuningOnly, filing, saved_plants, tuning

URL = "http://localhost:1234/v1/chat/completions"
OUT = DATA / "phase3" / "ai"
LETTERS = {"balance": "B", "income": "I", "cashflow": "C"}
ASK = """Below are the balance sheet, income statement and cash flow statement from one company's annual report, for this year and last year.
At most one number in the "this year" column may be wrong. Often none is.
Check that lines add up to their totals, that assets equal liabilities plus equity, that net income and cash agree between statements, \
and that signs and sizes make sense next to last year. Small differences of one or two units are rounding.
Dashes mean the filing gives no number.

{text}

Reply with only this JSON:
{{"wrong": true or false, "line": "the code of the one wrong line, such as B12, or an empty string", "reason": "one short sentence"}}"""
SCHEMA = {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": {
    "type": "object", "required": ["wrong", "line", "reason"], "additionalProperties": False,
    "properties": {"wrong": {"type": "boolean"}, "line": {"type": "string"}, "reason": {"type": "string"}}}}}
MODES = {"quick": {"suffix": " /no_think", "max_tokens": 400}, "thinking": {"suffix": " /think", "max_tokens": 4000}}


def unit_of(report: Report) -> Decimal:
    """Statements are shown in the unit they are printed in, so numbers stay short."""
    sizes = [int(f.decimals) for st in report.statements for r in st.rows for f in r.cells[:2]
             if f and f.unit == "USD" and f.decimals not in (None, "INF")]
    common = max(set(sizes), key=sizes.count) if sizes else 0
    return Decimal(1_000_000) if common <= -6 else Decimal(1000) if common <= -3 else Decimal(1)


def as_text(report: Report) -> tuple[str, dict[str, tuple]]:
    """The statements as the model sees them, and which line each code stands for."""
    unit, codes, out = unit_of(report), {}, []
    out.append({1: "All amounts in dollars", 1000: "Amounts in thousands", 1_000_000: "Amounts in millions"}[int(unit)] + ", except per share")

    def show(row, i):
        fact = row.cells[i] if i < len(row.cells) else None
        if fact is None:
            return "-"
        value = -fact.value if row.negate else fact.value
        return f"{(value / unit if fact.unit in ('USD', 'shares') else value).normalize():,f}"

    for st in report.statements:
        out.append(f"\n{NAMES[st.kind].upper()}\ncode | line | this year | last year")
        for n, row in enumerate(st.rows, 1):
            if row.is_heading:
                out.append(f"{'  ' * row.depth}{row.label}")
                continue
            code = f"{LETTERS[st.kind]}{n}"
            codes[code] = (st.kind, row.concept, row.dims, row.cells[0].fact_id if row.cells[0] else "")
            out.append(f"{code} | {'  ' * row.depth}{row.label} | {show(row, 0)} | {show(row, 1)}")
    return "\n".join(out), codes


def feeds(report: Report, kind: str, concept: str) -> set[str]:
    """The line itself and every total it goes into, from the company's own rules."""
    st = next(s for s in report.statements if s.kind == kind)
    rules, found, todo = Auditor(report)._rules_for(st), {concept}, [concept]
    while todo:
        part = todo.pop()
        for total, parts in rules:
            if part in dict(parts) and total not in found:
                found.add(total)
                todo.append(total)
    return found


@dataclass
class Answer:
    line: str  # empty when the model says nothing is wrong
    reason: str
    problem: str = ""


def read(text: str) -> Answer:
    text = re.sub(r"(?s)<think>.*?(</think>|$)", "", text)
    found = re.findall(r"(?s)\{[^{}]*\"wrong\"[^{}]*\}", text)
    try:
        d = json.loads(found[-1])
        code = re.search(r"[BIC]\d+", str(d.get("line", "")))
        if d["wrong"] is True and not code:
            return Answer("", str(d.get("reason", "")), "said something is wrong but named no line")
        return Answer(code[0] if d["wrong"] is True else "", str(d.get("reason", "")))
    except (IndexError, KeyError, ValueError):
        return Answer("", "", "no readable answer")


def ask(name: str, text: str, mode: str) -> dict:
    m, started = MODES[mode], time.time()
    body = {"model": name, "temperature": 0, "seed": 1, "max_tokens": m["max_tokens"],
            "messages": [{"role": "user", "content": ASK.format(text=text) + m["suffix"]}]}
    if mode == "quick":
        body["response_format"] = SCHEMA
    r = requests.post(URL, json=body, timeout=900)
    r.raise_for_status()
    d = r.json()
    choice, used = d["choices"][0], d.get("usage", {})
    answer = read(choice["message"].get("content") or "")
    if choice.get("finish_reason") == "length":
        answer.problem = "ran out of room"  # the real cause, even if what came back is unreadable
    print(f"    {mode}: {used.get('prompt_tokens')} tokens in, {used.get('completion_tokens')} out, {time.time() - started:.0f} s", flush=True)
    return {"seconds": round(time.time() - started, 1), "prompt_tokens": used.get("prompt_tokens"),
            "answer_tokens": used.get("completion_tokens"), **vars(answer)}


def judge(report: Report, p: plant.Plant, codes: dict, before: dict, after: dict) -> str:
    """Caught means naming the changed line, or a total it feeds, and not naming that line in the unchanged filing."""
    if after["problem"]:
        return plant.CANT
    if not after["line"] or after["line"] == before["line"]:
        return plant.MISSED
    kind, concept, _, fact_id = codes.get(after["line"], ("", "", (), ""))
    same = fact_id == p.fact_id or (kind == p.statement and concept in feeds(report, kind, p.concept) - {p.concept})
    return plant.CAUGHT if same else plant.MISSED


def measure() -> int:
    """Four tuning filings from short to long, unchanged and with one planted error, in both modes."""
    edgar, found = TuningOnly(), []
    for c in tuning():
        if c["set"] == "tuning":
            report = load(edgar, filing(edgar, c["10-K"]))
            found.append((len(as_text(report)[0]), c["company"], report))
    found.sort(key=lambda x: x[:2])
    picks = [found[round(q * (len(found) - 1))] for q in (0.1, 0.5, 0.9, 1)]
    OUT.mkdir(parents=True, exist_ok=True)
    engine, file = turns.engine(), OUT / "timing.json"
    old = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    rows = old["rows"] if (old.get("engine"), old.get("context")) == (engine, turns.CONTEXT) else []  # other settings, other speeds
    done = {(r["company"], r["mode"]) for r in rows}
    print("engine:", engine, "| already timed:", len(done), flush=True)
    with turns.model() as name:
        ask(name, "BALANCE SHEET\nB1 | Assets | 1 | 1", "quick")  # the first call also warms up the model
        for n, (size, company, report) in enumerate(picks):
            p = next(p for p in saved_plants(report.filing.accession)[n % 7:] if p.now)
            for mode in MODES:
                if (company, mode) in done:
                    continue
                turns.check()
                text, codes = as_text(report)
                before = ask(name, text, mode)
                with plant.planted(report, p):
                    after = ask(name, as_text(report)[0], mode)
                turns.check()  # another program may have slowed these two down, so they aren't kept
                rows.append({"company": company, "characters": size, "mode": mode, "kind": p.kind, "changed": p.label,
                             "unchanged": before, "planted": after, "result": judge(report, p, codes, before, after)})
                print(f"{company[:28]:28} {mode:8} {before['seconds']:6}s {after['seconds']:6}s  {p.kind}: {rows[-1]['result']}", flush=True)
                file.write_text(json.dumps({"engine": engine, "context": turns.CONTEXT, "tuning_characters": [f[0] for f in found], "rows": rows}, indent=1), encoding="utf-8")
    report_time([f[0] for f in found], rows)
    return 0


def report_time(sizes: list[int], rows: list[dict]) -> None:
    """The held-out run is 108 unchanged and 216 planted filings. Lengths come from tuning, because held-out filings stay closed."""
    average = sum(sizes) / len(sizes)
    for mode in MODES:
        calls = [(r["characters"], r[k]["seconds"]) for r in rows if r["mode"] == mode for k in ("unchanged", "planted")]
        per_call = [s for _, s in calls]
        by_size = sum(s for _, s in calls) / sum(c for c, _ in calls) * average
        low, high = sorted((sum(per_call) / len(per_call), by_size))
        print(f"{mode}: {min(per_call)} to {max(per_call)} seconds a filing. 324 filings: about {low * 324 / 3600:.1f} to {high * 324 / 3600:.1f} hours")


if __name__ == "__main__":
    try:
        sys.exit(turns.until_done(measure) if sys.argv[1:] == ["time"] else "Use: python -m phase3.ai time")
    except turns.Yield as e:
        sys.exit(f"Stopped: {e}")
