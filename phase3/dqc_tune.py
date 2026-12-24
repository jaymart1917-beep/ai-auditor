"""Runs the unmodified DQC rules on TUNING filings only.

    python -m phase3.dqc_tune unchanged    the 72 filings with no known corrections, all rules
    python -m phase3.dqc_tune corrected    the 20 corrected filings, all rules
    python -m phase3.dqc_tune copies       40 filings with one planted error each, all rules
    python -m phase3.dqc_tune numbers      the same 40, only the number-comparing rules, to prove nothing is lost

Each finished filing is saved, so it continues where it stopped. It never runs while the AI model is in use.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import psutil

from auditor import dqc
from auditor.edgar import DATA

from . import plant, turns
from .choose import HERE
from .tune import TuningOnly, filing, saved_plants, tuning

OUT = DATA / "phase3" / "dqc"
NEEDS, NUMBERS_NEED = int(3.5 * 2**30), 2 * 2**30  # a run needs about 3 GB, or 1.5 GB with only the number rules
SETTLE = 40  # seconds for a new run to reach most of its size
recent: list = []  # (when, run, needs) for runs that may still be growing
STARTING, POOL = threading.Lock(), ThreadPoolExecutor(2)
NUMBER_RULES = HERE / "dqc-number-rules.csv"  # chosen from the rules' own wording, before any result on these filings


def number_rules() -> set[str]:
    with open(NUMBER_RULES, encoding="utf-8") as f:
        return {r["rule"] for r in csv.DictReader(f)}


def number_pattern() -> str:
    return r"DQC\.US\.0?(" + "|".join(sorted(number_rules())) + r")(\.|$)"  # one rule's name has an extra zero


def with_error(instance: bytes, fact_id: str, was: str, now: str) -> bytes:
    """The filing's data file with one tagged number changed."""
    pattern = re.compile(rb'(<[^<>]*\sid="' + re.escape(fact_id.encode()) + rb'"[^<>]*>)([^<]*)(<)')
    found = pattern.findall(instance)
    if len(found) != 1 or float(found[0][1]) != float(was):
        raise ValueError(f"{fact_id} wasn't found exactly once with the expected number")
    return pattern.sub(lambda m: m[1] + now.encode() + m[3], instance)


def chosen_copies() -> list[plant.Plant]:
    """40 filings in hash order, one error each, taking the 7 kinds in turn."""
    accessions = sorted((c["10-K"]["accession"] for c in tuning() if c["set"] == "tuning"),
                        key=lambda a: hashlib.sha256(f"{plant.SEED}:dqc:{a}".encode()).hexdigest())
    out = []
    for a in accessions:
        mine = {p.kind: p for p in saved_plants(a) if p.now}
        kind = plant.KINDS[len(out) % len(plant.KINDS)]
        if kind in mine and len(out) < 40:
            out.append(mine[kind])
    return out


def jobs(what: str) -> list[tuple[str, dict, plant.Plant | None]]:
    by_accession = {c["10-K"]["accession"]: c for c in tuning()}
    if what in ("unchanged", "corrected"):
        wanted = "tuning" if what == "unchanged" else "tuning, corrected"
        return [(a, c, None) for a, c in by_accession.items() if c["set"] == wanted]
    return [(p.accession, by_accession[p.accession], p) for p in chosen_copies()]


def prepare(company: dict, p: plant.Plant | None) -> tuple[Path, int]:
    edgar = TuningOnly()  # one per thread, because its index can't be shared
    instance, year = dqc.unpack(edgar, filing(edgar, company["10-K"]))
    if p is None:
        return instance, year
    folder = instance.parent.with_name(instance.parent.name + "-copy")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    for f in instance.parent.iterdir():
        if f.name.endswith((".xml", ".xsd")) and f.name != "log.xml":
            shutil.copy(f, folder)
    copy = folder / instance.name
    copy.write_bytes(with_error(copy.read_bytes(), p.fact_id, p.was, p.now))
    return copy, year


def room_needed(now: float, needs: int) -> int:
    """Free memory a new run needs. A run that just started hasn't taken its share yet, so that is counted too."""
    recent[:] = [r for r in recent if now - r[0] < SETTLE and not r[1].done()]
    return dqc.KEEP_FREE + needs + sum(r[2] for r in recent)


def when_there_is_room(run, tries: int = 3, needs: int = NEEDS):
    """Start only with enough free memory, and try again if other programs then take it."""
    for left in reversed(range(tries)):
        end = time.time() + 1800
        with STARTING:  # one at a time, so two runs don't count the same free memory
            while psutil.virtual_memory().available < room_needed(time.time(), needs):
                if time.time() > end:
                    raise turns.Yield("Too little free memory for 30 minutes")
                time.sleep(2)
            turns.check()
            running = POOL.submit(run)
            recent.append((time.time(), running, needs))
        try:
            return running.result()
        except dqc.LowMemory as e:
            if not left:
                raise turns.Yield(f"{e}, {tries} times") from None


def one(what: str, company: dict, p: plant.Plant | None, rules: str) -> dict:
    turns.check()
    started, out = time.time(), {"company": company["company"], "plant": vars(p) if p else None}
    try:
        instance, year = prepare(company, p)
        findings, failed = when_there_is_room(lambda: dqc.run(instance, year, rules), needs=NUMBERS_NEED if rules else NEEDS)
        out |= {"year": year, "findings": findings, "rules_that_failed": failed}
    except (dqc.CouldNotRun, ValueError) as e:
        out["could_not_run"] = str(e)
    return out | {"seconds": round(time.time() - started)}


def main(what: str) -> int:
    folder, rules = OUT / what, number_pattern() if what == "numbers" else ""
    folder.mkdir(parents=True, exist_ok=True)
    todo = [j for j in jobs(what) if not (folder / f"{j[0]}.json").exists()]
    if todo:
        dqc.setup(TuningOnly(), {2023, 2024})
    print(f"{what}: {len(todo)} to run", flush=True)
    with ThreadPoolExecutor(2) as pool:
        running = {pool.submit(one, what, c, p, rules): a for a, c, p in todo}
        for n, done in enumerate(as_completed(running), 1):
            try:
                result = done.result()
            except turns.Yield as e:
                pool.shutdown(cancel_futures=True)
                print(f"Stopped: {e}. Finished filings are saved.", flush=True)
                return 2
            (folder / f"{running[done]}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
            print(f"{n}/{len(todo)} {result['company'][:32]}: " + (result.get("could_not_run") or f"{len(result['findings'])} findings")
                  + f", {result['seconds']} s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
