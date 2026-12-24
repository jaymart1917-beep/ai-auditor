"""One step of the held-out run, in its own process: python -m phase3.heldout_steps STEP FOLDER. Started only by phase3/heldout.py.

Nothing at the top may load the checks, because each process first has to choose the tagged version (phase3/frozen.py).
A dry run differs in four places only: the reader, a made-up AI, made-up DQC findings and no waiting for the forecast.
"""
from __future__ import annotations

import csv
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

import psutil

from . import frozen, heldout, turns

MAIN_VERSION = frozen.VERSIONS[-1]
WORKERS = 4  # the same as in tuning
# These say something about the computer, not the filing. The step stops, saves nothing for that filing and can be run again.
OURS = (turns.Yield, OSError, MemoryError, sqlite3.Error, psutil.Error, subprocess.SubprocessError)


def use(tag: str, out: Path) -> None:
    """Every process of a step starts here."""
    frozen.FOLDER = out / "frozen"
    frozen.use(tag)


def reader(record: dict):
    if record["dry_run"]:
        from .tune import TuningOnly
        return TuningOnly()
    from .heldout_files import HeldOutOnly
    return HeldOutOnly()


def give_way(record: dict) -> None:
    if not record["dry_run"]:
        turns.check()


def todo(record: dict, out: Path, step: str) -> list[dict]:
    """The step's companies that aren't finished, in the order of the saved list."""
    known = {c["10-K"]["accession"]: c for c in heldout.companies("tuning" if record["dry_run"] else "held-out")}
    return [known[a] for a in heldout.expected(record, step) if not (out / step / f"{a}.json").exists()]


def about(company: dict) -> dict:
    return {"set": company["set"], "company": company["company"], "accession": company["10-K"]["accession"]}


def reports(edgar, company: dict):
    """This year's and last year's statements, read exactly as in tuning."""
    from auditor.statements import load
    from .tune import filing
    report, prior = load(edgar, filing(edgar, company["10-K"])), company.get("year before", {})
    return report, load(edgar, filing(edgar, prior)) if prior.get("accession") and not prior["problem"] else None


# Planted errors and checks

def draw(record: dict, out: Path, company: dict) -> dict:
    """Three lines, all 7 kinds, and one prior-year number. DQC's line is the one the tuning draw picks from the same three."""
    from . import plant
    try:
        report, last_year = reports(reader(record), company)
        plants = plant.draw(report, last_year, "statement")
        one_line = [p for p in plant.draw(report, last_year, "filing") if p.kind != plant.PRIOR]
        if not all(p in plants for p in one_line):
            raise SystemExit("STOPPED: DQC's line isn't one of the drawn lines")
    except OURS:
        raise
    except Exception as e:
        return about(company) | {"error": f"{type(e).__name__}: {e}", "plants": [], "dqc_statement": ""}
    return about(company) | {"plants": [asdict(p) for p in plants], "dqc_statement": one_line[0].statement if one_line else ""}


def sort_correction(record: dict, out: Path, company: dict) -> dict:
    """Within or outside what the checks test, from the original and corrected numbers alone."""
    from . import groups
    with open(heldout.HERE / "labels.csv", encoding="utf-8") as f:
        label = {r["original"]: r for r in csv.DictReader(f)}[company["10-K"]["accession"]]
    found, why = groups.decide(reader(record), company, label["label"])
    return about(company) | {"label": label["label"], "changed_only_before_notice": label["changed_only_before_notice"], "group": found, "why": why}


def check(record: dict, out: Path, company: dict) -> dict:
    """The same work and the same row as phase3.tune.one, with the plants that were saved before any check ran."""
    from auditor.checks import Auditor
    from . import plant
    from .tune import results_of
    try:
        report, last_year = reports(reader(record), company)
        before = Auditor(report, last_year).run()
    except OURS:
        raise
    except Exception as e:
        return about(company) | {"error": f"{type(e).__name__}: {e}"}
    row = about(company) | {"link": report.filing.doc_url, "prior_link": last_year.filing.doc_url if last_year else "",
                            "statements": [s.kind for s in report.statements], "results": results_of(before)}
    if not company["set"].endswith("corrected"):
        plants = [plant.Plant(**p) for p in heldout.read(out / "plants" / f"{row['accession']}.json")["plants"]]
        row["plants"] = [asdict(p) | plant.test(report, last_year, before, p) for p in plants]
    return row


def one(job: tuple) -> str:
    record, out, step, company = job
    give_way(record)
    started = time.time()
    row = {"plants": draw, "groups": sort_correction}.get(step, check)(record, out, company)
    heldout.save(out / step / f"{row['accession']}.json", row)
    return f"{row['company'][:40]}: {row.get('error') or str(len(row.get('plants', []))) + ' planted errors'}, {time.time() - started:.0f} s"


def on_all_cores(record: dict, out: Path, step: str) -> None:
    tag = step if step in frozen.VERSIONS else MAIN_VERSION
    jobs = [(record, out, step, c) for c in todo(record, out, step)]
    with ProcessPoolExecutor(1 if record["dry_run"] else WORKERS, initializer=use, initargs=(tag, out)) as pool:
        report_each(pool, {pool.submit(one, j): j for j in jobs})


def report_each(pool, running: dict) -> None:
    for n, done in enumerate(as_completed(running), 1):
        try:
            print(f"{n}/{len(running)} {done.result()}", flush=True)
        except BaseException:  # let the ones under way finish and be saved, but start no more
            pool.shutdown(cancel_futures=True)
            raise


# DQC

def number_changed(source: Path, p) -> Path:
    """A copy of the unpacked filing with one number changed, as in phase3.dqc_tune.prepare."""
    from . import dqc_tune
    folder = source.parent.with_name(source.parent.name + "-copy")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for f in source.parent.iterdir():
        if f.name.endswith((".xml", ".xsd")) and f.name != "log.xml":
            shutil.copy(f, folder)
    copy = folder / source.name
    copy.write_bytes(dqc_tune.with_error(copy.read_bytes(), p.fact_id, p.was, p.now))
    return copy


def rules_on(record: dict, company: dict, p, only: str) -> dict:
    """The same row as phase3.dqc_tune.one saves."""
    from auditor import dqc
    from . import dqc_tune
    from .tune import filing
    give_way(record)
    started, out = time.time(), {"plant": asdict(p) if p else None}
    try:
        edgar = reader(record)  # one per thread, because its index can't be shared
        instance, year = dqc.unpack(edgar, filing(edgar, company["10-K"]))
        if p:
            instance = number_changed(instance, p)
        findings, failed = made_up_findings(instance, p) if record["dry_run"] else \
            dqc_tune.when_there_is_room(lambda: dqc.run(instance, year, only), needs=dqc_tune.NUMBERS_NEED if only else dqc_tune.NEEDS)
        out |= {"year": year, "findings": findings, "rules_that_failed": failed}
    except OURS:
        raise
    except Exception as e:  # a filing without the files DQC needs must not stop the rest
        out["could_not_run"] = str(e) if isinstance(e, (dqc.CouldNotRun, ValueError)) else f"{type(e).__name__}: {e}"
    return out | {"seconds": round(time.time() - started)}


def made_up_findings(instance: Path, p) -> tuple[list[dict], list[str]]:
    """For the dry run: one finding that names the planted number, read back from the copy."""
    if not p:
        return [], []
    if f">{p.now}<".encode() not in instance.read_bytes():
        raise SystemExit("STOPPED: the planted number isn't in the copy")
    return [{"rule": "DQC.US.0118.0", "level": "error", "message": f"Made up: {p.concept.split('_')[-1]} is {p.now}"}], []


def dqc_filing(record: dict, out: Path, step: str, company: dict) -> str:
    from . import dqc_tune, plant
    name = f"{company['10-K']['accession']}.json"
    if step != "dqc-planted":
        row = about(company) | rules_on(record, company, None, "")
        heldout.save(out / step / name, row)
        return f"{row['company'][:40]}: {row.get('could_not_run') or str(len(row['findings'])) + ' findings'}, {row['seconds']} s"
    drawn = heldout.read(out / "plants" / name)
    plants = [plant.Plant(**p) for p in drawn["plants"] if p["statement"] == drawn["dqc_statement"] and p["kind"] != plant.PRIOR]
    part = out / "partial" / step / name  # finished copies of a filing that isn't finished
    row = heldout.read(part) if part.exists() else about(company) | {"copies": []}
    for p in plants[len(row["copies"]):]:  # one after another, because they share a folder
        row["copies"].append(rules_on(record, company, p, dqc_tune.number_pattern()) if p.now else {"plant": asdict(p), "nothing_planted": True})
        heldout.save(part, row)
    heldout.save(out / step / name, row)
    part.unlink(missing_ok=True)
    return f"{row['company'][:40]}: {len(row['copies'])} copies, {sum(c.get('seconds', 0) for c in row['copies'])} s"


def same_order() -> None:
    """Python shuffles its internal ordering at every start, and DQC rule 0118 finds different things in different orderings.
    A fixed one makes the Arelle programs started after this repeatable. The rules themselves aren't touched."""
    os.environ["PYTHONHASHSEED"] = "0"


def dqc_step(record: dict, out: Path, step: str) -> None:
    use(MAIN_VERSION, out)
    same_order()
    from auditor import dqc
    if record["dry_run"]:
        dqc.TOOLS = out / "tools"  # a tuning run may be using the real working folder
    else:
        dqc.setup(reader(record), set(heldout.DQC_YEARS))
    with ThreadPoolExecutor(1 if record["dry_run"] else 2) as pool:
        report_each(pool, {pool.submit(dqc_filing, record, out, step, c): c for c in todo(record, out, step)})


# AI

def two_errors(plants: list, wanted: tuple[str, ...]) -> list[tuple[str, object]]:
    """[(kind in the list, plant)]. A kind that rounding left unchanged is replaced by the next one that isn't used yet."""
    from .plant import KINDS
    usable, out = {p.kind: p for p in plants if p.now}, []
    for kind in wanted:
        start = KINDS.index(kind)
        used = [p.kind for _, p in out]
        found = next((k for k in KINDS[start:] + KINDS[:start] if k in usable and k not in used), None)
        if found:
            out.append((kind, usable[found]))
    return out


def locked_setup(record: dict) -> dict:
    """The locked AI setup, or a stop if the code, the engine or the prompt isn't the one that was locked."""
    from . import ai_retry
    setup = heldout.read(heldout.HERE / "ai-setup.json")
    now = {"prompt_sha256": heldout.sha(ai_retry.ASK.encode()), "thinking_limit": ai_retry.THINK, "context": turns.CONTEXT, "model": turns.MODEL,
           "engine": record["engine"] if record["dry_run"] else turns.engine()}
    if changed := [k for k, v in now.items() if setup[k] != v]:
        raise SystemExit(f"STOPPED: not the locked AI setup: {', '.join(changed)}")
    return setup


def ask_about(record: dict, out: Path, company: dict, wanted: tuple[str, str], name: str, setup: dict) -> dict:
    """One unchanged and two changed versions, asked and marked exactly as in phase3.ai_retry."""
    from . import ai_retry, plant
    from .ai import judge
    saved, part = f"{company['10-K']['accession']}.json", out / "partial" / "ai" / f"{company['10-K']['accession']}.json"
    drawn, mode = heldout.read(out / "plants" / saved), setup["locked_mode"]
    row = heldout.read(part) if part.exists() else about(company) | {"mode": mode, "engine": setup["engine"], "errors": []}

    def ask(text: str) -> dict:
        give_way(record)
        answer = ai_retry.ask(name, text, mode)
        give_way(record)  # another program may have slowed this one down, so it isn't kept
        if answer["problem"].startswith("couldn't run") and not record["dry_run"] and name not in {m.get("identifier") for m in turns.loaded()}:
            raise turns.Yield("the model is no longer loaded")  # that says nothing about the filing
        return answer

    try:
        report = reports(reader(record), company)[0]
        text, codes = ai_retry.compact(report)
        mine = [plant.Plant(**p) for p in drawn["plants"] if p["statement"] == drawn["dqc_statement"] and p["kind"] != plant.PRIOR]
        if "unchanged" not in row:
            row["unchanged"] = ask(text)
            heldout.save(part, row)
        for kind, p in two_errors(mine, wanted)[len(row["errors"]):]:
            with plant.planted(report, p):
                answer = ask(ai_retry.compact(report)[0])
            row["errors"].append({"wanted_kind": kind, "kind": p.kind, "changed": p.label, "concept": p.concept, "plant": asdict(p),
                                  "planted": answer, "result": judge(report, p, codes, row["unchanged"], answer)})
            heldout.save(part, row)
    except OURS:
        raise
    except Exception as e:
        row["error"] = f"{type(e).__name__}: {e}"
    heldout.save(out / "ai" / saved, row)
    part.unlink(missing_ok=True)
    return row


def ai_step(record: dict, out: Path) -> None:
    use(MAIN_VERSION, out)
    from . import ai_heldout, ai_retry
    setup = locked_setup(record)
    if record["dry_run"]:
        ai_retry.complete = made_up_model
        kinds = {a: ai_heldout.kinds(n) for n, a in enumerate(record["filings"]["ai"])}
    else:
        kinds = {r["accession"]: (r["error_1"], r["error_2"]) for r in heldout.ai_list()}
    left = todo(record, out, "ai")
    with nullcontext("made-up") if record["dry_run"] else turns.model() as name:
        for n, company in enumerate(left, 1):
            row = ask_about(record, out, company, kinds[company["10-K"]["accession"]], name, setup)
            print(f"{n}/{len(left)} {row['company'][:40]}: " + (row.get("error") or f"unchanged: {row['unchanged']['line'] or row['unchanged']['problem'] or 'NONE'}, "
                  + ", ".join(f"{e['kind']}: {e['result']}" for e in row["errors"])), flush=True)


def made_up_model(name: str, prompt: str, limit: int, stop: list[str]) -> tuple[str, dict]:
    return ("NONE" if limit == 12 else "Made up.", {"prompt_tokens": len(prompt) // 3 if limit == 1 else 0, "completion_tokens": min(limit, 3)})


def main(step: str, out: Path) -> int:
    if step not in heldout.STEPS:
        raise SystemExit(f"No such step: {step}")
    record = heldout.read(out / "run.json")
    frozen.FOLDER = out / "frozen"
    frozen.prepare(MAIN_VERSION if step not in frozen.VERSIONS else step)
    before = ("plants", "groups")
    if any(not (out / s / f"{a}.json").exists() for s in before[:before.index(step) if step in before else 2] for a in heldout.expected(record, s)):
        raise SystemExit("STOPPED: every planted error and every correction's group has to be saved before anything else runs")
    try:
        if step == "ai":
            ai_step(record, out)
        elif step.startswith("dqc"):
            dqc_step(record, out, step)
        else:
            on_all_cores(record, out, step)
    except turns.Yield as e:
        print(f"Stopped: {e}. Finished filings are saved.", flush=True)
        return heldout.PAUSED
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
