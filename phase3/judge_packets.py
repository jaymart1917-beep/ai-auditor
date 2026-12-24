"""Hands the flags out for judging and collects the labels. It holds no rule and changes no result.

    python -m phase3.judge_packets make ROUND PARTS FOLDER      one packet per part. A company is never split
    python -m phase3.judge_packets collect ROUND FOLDER         reads the parts' answers into that round's label file
    python -m phase3.judge_packets find PATTERN COMPANY         more context: every sentence or row of both filings with these words
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from .false_alarms import CANT_TELL, OURS, REAL
from .heldout_judge import FIRST, NOT_FOUND, NOTES, ROUND_COLUMNS, SECOND, SHEET, save, shuffled
from .heldout_score import rows_of

ROUNDS = {"1": FIRST, "2": SECOND}
KEEP = ("id", "check", "type", "line", "period", "printed", "printed_as", "printed_quote", "printed_where", "compared_with", "compared_with_is", "compared_as",
        "compared_quotes", "compared_where", "difference", "this_filing", "year_before")


def split(sheet: list[dict], blank: list[dict], notes: list[dict], parts: int, seed: str) -> list[dict]:
    """Flags that need judging, in parts of about the same amount of reading. Each round gets other groups of companies."""
    wanted = {r["id"] for r in blank if r["reason"] != NOT_FOUND}
    flags, hits = defaultdict(list), defaultdict(list)
    for r in sheet:
        if r["id"] in wanted:
            flags[r["company"]].append({k: r[k] for k in KEEP})
    for n in notes:
        if n["company"] in flags:
            hits[n["company"]].append({k: n[k] for k in ("filing", "words", "flags", "matches", "quote")})
    out = [{"companies": []} for _ in range(min(parts, len(flags)))]
    size = [0] * len(out)
    for c in sorted(flags, key=lambda c: (-len(flags[c]) - len(hits[c]) // 40, shuffled(seed, c))):
        n = min(range(len(out)), key=lambda i: (size[i], shuffled(seed, f"{c}:{i}")))
        out[n]["companies"].append({"company": c, "flags": sorted(flags[c], key=lambda f: shuffled(seed, f["id"])), "hits": hits[c]})
        size[n] += len(flags[c]) + len(hits[c]) // 40 + 3
    return out


def collect(blank: list[dict], answers: list[dict]) -> list[dict]:
    """The round's file with every label filled in once. Anything missing, extra or unknown is refused."""
    given = {}
    for a in answers:
        if a["id"] in given:
            raise SystemExit(f"REFUSED: flag {a['id']} was answered twice")
        if a["label"] not in (REAL, OURS, CANT_TELL) or not a["reason"].strip():
            raise SystemExit(f"REFUSED: flag {a['id']} has no valid label and reason")
        given[a["id"]] = a
    open_ = {r["id"] for r in blank if r["reason"] != NOT_FOUND}
    if given.keys() != open_:
        raise SystemExit(f"REFUSED: {len(open_ - given.keys())} flags have no answer and {len(given.keys() - open_)} answers belong to no flag")
    return [r | ({"label": given[r["id"]]["label"], "reason": " ".join(given[r["id"]]["reason"].split())} if r["id"] in given else {}) for r in blank]


def find(texts: list[tuple[str, str]], pattern: str, limit: int = 60) -> list[str]:
    wanted, out = re.compile(f"(?i){pattern}"), []
    for text, _ in texts:
        if m := wanted.search(text):
            out.append(text if len(text) <= 1500 else "…" + text[max(0, m.start() - 700):m.end() + 700] + "…")
    out = list(dict.fromkeys(out))
    return out if len(out) <= limit else [*out[:limit], f"NOT COMPLETE: {len(out) - limit} more results aren't shown. Search again with narrower words"]


def texts_of(company: str) -> list[tuple[str, list]]:
    from . import heldout
    from .heldout_files import HeldOutOnly
    from .heldout_judge import Pages
    from .tune import filing
    from auditor.statements import load
    edgar, c = HeldOutOnly(), next(c for c in heldout.companies("held-out") if c["set"] == "held-out" and c["company"] == company)
    out = []
    for name, role in (("this filing", "10-K"), ("last year's filing", "year before")):
        x = c.get(role, {})
        if x.get("accession") and not x["problem"]:
            out.append((name, Pages(load(edgar, filing(edgar, x))).texts))
    return out


def main(words: list[str]) -> int:
    csv.field_size_limit(10**9)
    if len(words) == 4 and words[0] == "make":
        folder = Path(words[3]) / f"round-{words[1]}"
        folder.mkdir(parents=True, exist_ok=True)
        packets = split(rows_of(SHEET), rows_of(ROUNDS[words[1]]), rows_of(NOTES), int(words[2]), f"round {words[1]}")
        for n, p in enumerate(packets, 1):
            (folder / f"packet-{n}.json").write_text(json.dumps(p, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"packet-{n}: {len(p['companies'])} companies, {sum(len(c['flags']) for c in p['companies'])} flags, {sum(len(c['hits']) for c in p['companies'])} hits")
        return 0
    if len(words) == 3 and words[0] == "collect":
        file, folder = ROUNDS[words[1]], Path(words[2]) / f"round-{words[1]}"
        answers = [a for f in sorted(folder.glob("answer-*.json")) for a in json.loads(f.read_text(encoding="utf-8"))]
        save(file, ROUND_COLUMNS, collect(rows_of(file), answers))
        print(f"{len(answers)} labels saved in {file.name}")
        return 0
    if len(words) == 3 and words[0] == "find":
        for name, texts in texts_of(words[2]):
            print(f"== {name}")
            print("\n".join(f"- {t}" for t in find(texts, words[1])))
        return 0
    raise SystemExit("Use: python -m phase3.judge_packets make ROUND PARTS FOLDER | collect ROUND FOLDER | find PATTERN COMPANY")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
