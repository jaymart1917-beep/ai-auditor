"""Measures the year-to-year check on all 180 judged filings (CHECK5.md). These filings are practice material, so none of this is a fair score.

    python -m phase3.check5 run NAME [TAG]     check 5 with the working copy, or with a frozen version such as checks-v3
    python -m phase3.check5 compare OLD NEW    false alarms, planted errors and real flags, side by side
"""
from __future__ import annotations

import csv
import json
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from pathlib import Path

HERE, OUT = Path(__file__).resolve().parent, Path(__file__).resolve().parent.parent / "data" / "phase3" / "check5"
EXTRA, EACH = ("0.5%", "5%", "20%", "swapped digits", "wrong sign"), 12
MAIN, CANT = "checks-v3", "Couldn't check"


def prepare(tag: str) -> None:
    """checks-v4 has a lock file of its own, because frozen.py and frozen.json are part of the finished held-out run's fingerprint."""
    from . import frozen
    kept = frozen.LOCK
    frozen.LOCK = HERE / "frozen-v4.json" if tag == "checks-v4" else kept
    try:
        frozen.prepare(tag)
    finally:
        frozen.LOCK = kept


def start(tag: str) -> None:
    if tag:
        from . import frozen
        frozen.use(tag)


def jobs() -> list[tuple[str, dict]]:
    from . import heldout, tune
    return ([("tuning", c) for c in tune.tuning() if c["set"] == "tuning"]
            + [("held-out", c) for c in heldout.companies("held-out") if c["set"] == "held-out"])


def extra(report, last_year) -> list:
    """More wrong numbers in the year before, on lines that last year's filing shows too. The lines and kinds depend only on the filing."""
    from . import plant
    accession = report.filing.accession
    lines = [(st, row, i) for st in report.statements for row in st.rows for i, f in enumerate(row.cells)
             if i and f and f.unit == "USD" and f.fact_id and f.value and plant.covering(report, last_year, st, row, i) == "5"]
    r = plant.rng(accession, "check 5, extra lines")
    out = []
    for n, (st, row, i) in enumerate(r.sample(lines, min(EACH, len(lines)))):
        fact, kind = row.cells[i], EXTRA[n % len(EXTRA)]
        new = plant.changed(fact, kind, None, plant.rng(accession, "check 5", fact.fact_id, kind))
        if new is not None:
            out.append(plant.Plant(accession, st.kind, row.concept, row.label, fact.fact_id, kind, str(fact.value), str(new), "5"))
    return out


def weight(job: tuple[str, dict]) -> int:
    """The slowest filings go first, so that no single one is left at the end."""
    from auditor.edgar import DATA
    folder = DATA / "phase3" / "check5" / "seconds.json"
    return json.loads(folder.read_text(encoding="utf-8")).get(job[1]["10-K"]["accession"], 0) if folder.exists() else 0


def one(job: tuple[str, dict]) -> dict:
    from auditor.checks import Auditor
    from . import plant, tune
    from .heldout import OUT as SAVED, read
    from .heldout_files import HeldOutOnly
    from .heldout_steps import reports
    where, company = job
    began = time.time()
    report, last_year = reports(tune.TuningOnly() if where == "tuning" else HeldOutOnly(), company)
    row = {"set": where, "company": company["company"], "accession": report.filing.accession}
    result = Auditor(report, last_year).prior_year()
    row["results"] = tune.results_of([result])
    drawn = tune.saved_plants(row["accession"]) if where == "tuning" else [plant.Plant(**p) for p in read(SAVED / "plants" / f"{row['accession']}.json")["plants"]]
    row["plants"] = []
    for group, plants in (("one per filing", [p for p in drawn if p.kind == plant.PRIOR and p.now]), ("extra", extra(report, last_year) if last_year else [])):
        for p in plants:
            with plant.planted(report, p):
                after = None
                try:
                    after = Auditor(report, last_year).prior_year()
                    found = plant.judge(p, [result], [after])
                except Exception as e:  # counts as not caught, and is shown
                    found = {"result": "Crashed", "caught_by": f"{type(e).__name__}: {e}", "wrongly_explained": "", "wrong_place": ""}
            row["plants"].append({"note": next((t.note for t in (after.tests if after else []) if t.label == "Explained" and any(x and x.fact.fact_id == p.fact_id for x in (t.printed, *t.parts))), ""), "group": group, "label": p.label, "statement": p.statement, "kind": p.kind, "was": p.was, "now": p.now, "covered": bool(p.covered_by)} | found)
    row["seconds"] = round(time.time() - began, 1)
    return row


def run(name: str, tag: str = "") -> None:
    started = time.time()
    if tag:
        prepare(tag)
    with ProcessPoolExecutor(10, initializer=start, initargs=(tag,)) as pool:
        rows = list(pool.map(one, sorted(jobs(), key=weight, reverse=True), chunksize=1))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    (OUT / "seconds.json").write_text(json.dumps({r["accession"]: r["seconds"] for r in rows}), encoding="utf-8")
    print(f"{name}: {len(rows)} filings, {sum(len(r['plants']) for r in rows)} planted errors, {time.time() - started:.0f} s")


def number(text) -> str:
    return str(Decimal(text).normalize()) if text not in ("", None) else ""


def same(company, check, line, period, printed, difference) -> tuple:
    return company, str(check), line, period, number(printed), number(difference)


def labels() -> dict[tuple, dict]:
    """Every judged flag of both sets, by the two numbers compared."""
    out = {}
    with open(HERE / "flags-tuning-each.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[same(r["company"], r["check"], r["line"], r["period"], r["printed"], r["difference"])] = r
    final = {r["id"]: r for r in csv.DictReader(open(HERE / "heldout-flag-labels.csv", encoding="utf-8"))}
    with open(HERE / "heldout-flags.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[same(r["company"], r["check"], r["line"], r["period"], r["printed"], r["difference"])] = r | {"label": final[r["id"]]["label"], "reason": final[r["id"]]["reason"]}
    return out


def flags(rows: list[dict]) -> list[dict]:
    return [{"set": r["set"], "company": r["company"], "key": same(r["company"], x["check"], t["name"], t["period"], t["printed"], t["difference"]), "note": t["note"]}
            for r in rows for x in r["results"] for t in x["tests"] if t["label"] == "Needs review"]


def others(where: str) -> list[dict]:
    """The flags of checks 1 to 4, which don't change here, from checks-v3's saved results."""
    from . import heldout, tune
    if where == "tuning":
        rows = [r for r in json.loads((tune.OUT / f"{MAIN}.json").read_text(encoding="utf-8"))["rows"] if r["set"] == "tuning"]
    else:
        rows = [heldout.read(heldout.OUT / MAIN / f"{c['10-K']['accession']}.json") for w, c in jobs() if w == where]
    return flags([r | {"set": where, "results": [x for x in r["results"] if x["check"] != 5]} for r in rows])


def share(k: int, n: int) -> str:
    return f"{k} of {n} ({k / max(n, 1):.1%})"


def compare(old: str, new: str) -> list[str]:
    known, runs = labels(), {n: json.loads((OUT / f"{n}.json").read_text(encoding="utf-8")) for n in (old, new)}
    out = ["These filings are practice material, so none of this is a fair score.", ""]
    for where in ("tuning", "held-out"):
        rest = others(where)
        out.append(f"{where}, now practice" if where == "held-out" else where)
        for name, rows in runs.items():
            rows = [r for r in rows if r["set"] == where]
            five = flags(rows)
            for title, found in (("check 5 alone", five), ("all five checks", five + rest)):
                real = [f for f in found if known.get(f["key"], {}).get("label") == "real"]
                false = {f["company"] for f in found} - {f["company"] for f in real}
                out.append(f"  {name:12} {title:16} false alarms by filing {share(len(false), len(rows)):18} wrong individual flags {share(len(found) - len(real), len(found)):20} "
                           f"real flags {len(real):3}, not judged yet {sum(f['key'] not in known for f in found)}")
        for name, rows in runs.items():
            for group in ("one per filing", "extra"):
                p = [x for r in rows if r["set"] == where for x in r["plants"] if x["group"] == group and x["covered"]]
                c = Counter(x["result"] for x in p)
                out.append(f"  {name:12} planted, {group:15} caught {share(c['Caught'], len(p)):20} missed {c['Missed']}, couldn't check {c[CANT]}, crashed {c['Crashed']}, "
                           f"wrongly explained {sum(bool(x['wrongly_explained']) for x in p)}")
    a, b = ({f["key"]: f for f in flags(runs[n])} for n in (old, new))
    gone = [k for k in a if k not in b]
    helped = defaultdict(set)
    for k in gone:
        helped[known.get(k, {}).get("label", "not judged")].add(k)
    out += ["", f"No longer raised by {new}: " + ", ".join(f"{len(v)} {k} in {len({x[0] for x in v})} companies" for k, v in helped.items())]
    out += [f"  LOST real flag: {k[0]}, {k[2]}, {k[3]}" for k in sorted(helped["real"])]
    out += [f"  new flag, not judged: {k[0]}, {k[2]}, {k[3]}: {k[4]}, difference {k[5]}" for k in sorted(set(b) - set(a)) if k not in known]
    out += [f"  raised again ({known[k]['label']}): {k[0]}, {k[2]}, {k[3]}" for k in sorted(set(b) - set(a)) if k in known]
    return out


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(*sys.argv[2:])
    else:
        print("\n".join(compare(*sys.argv[2:])))
