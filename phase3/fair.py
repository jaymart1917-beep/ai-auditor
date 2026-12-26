"""Runs the fair test of checks-v4, with checks-v3 beside it, by the rules in FAIRTEST.md. Nothing is judged or scored here.

    python -m phase3.fair approve            the project owner's go-ahead, after the filings are downloaded. It runs nothing
    python -m phase3.fair run                runs both frozen versions once, or continues where it stopped
    python -m phase3.fair run practice       the same code on the 108 filings of the first held-out test, to rehearse

Saved in data/phase3/fair/<step>/<accession>.json. plants/ is drawn and saved before any check runs. A row of checks-v3/ or checks-v4/ has every
comparison that isn't a Pass, and every planted error with its result for all five checks, for checks 1 to 4 and for check 5.
"""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from importlib import metadata
from pathlib import Path

from . import check5, frozen, heldout, heldout_steps, turns  # nothing here may load the working copy of the checks

ROOT, HERE = heldout.ROOT, heldout.HERE
OLD, MAIN = VERSIONS = ("checks-v3", "checks-v4")
STEPS = ("plants", *VERSIONS)
GROUPS = {"all five checks": (1, 2, 3, 4, 5), "checks 1 to 4": (1, 2, 3, 4), "check 5": (5,)}
WORKERS = 8
OURS = (OSError, MemoryError, *heldout_steps.OURS)  # about the computer, not the filing: the step stops and can be run again


@dataclass(frozen=True)
class Place:
    """Which filings are used and where everything is saved."""
    set: str
    manifest: Path
    list: Path
    out: Path
    records: Path

    def file(self, name: str) -> Path:
        return self.records / f"fair-{name}"

    @property
    def real(self) -> bool:
        return self.set == "fair test"


DATA = ROOT / "data" / "phase3"
FAIR = Place("fair test", DATA / "fair-filings.json", HERE / "fair-companies.csv", DATA / "fair", HERE)
PRACTICE = Place("held-out", DATA / "filings.json", HERE / "companies.csv", DATA / "fair-practice", DATA / "fair-practice" / "records")


def place(words: list[str]) -> tuple[Place, list[str]]:
    return (PRACTICE, [w for w in words if w != "practice"]) if "practice" in words else (FAIR, words)


def companies(p: Place) -> list[dict]:
    return [c for c in heldout.companies(p.set, p.manifest) if c["set"] == p.set]


def reader(p: Place):
    if p.real:
        from .fair_files import FairOnly
        return FairOnly()
    from .heldout_files import HeldOutOnly
    return HeldOutOnly()


# --- the go-ahead ---
def fingerprints(names: list[str] | None = None) -> dict[str, str]:
    """What must stay the same from the go-ahead to the last score. Line endings don't count."""
    names = names or sorted([f"phase3/{f.name}" for f in HERE.glob("*.py")] + ["phase3/fair-companies.csv", "phase3/frozen.json", "phase3/frozen-v4.json",
                            "phase3/judge-brief.md", "requirements.txt", FAIR.manifest.relative_to(ROOT).as_posix()])
    out = {n: heldout.sha((ROOT / n).read_bytes().replace(b"\r\n", b"\n")) if (ROOT / n).exists() else "missing" for n in names}
    return out | {tag: frozen.digest(frozen.tagged(tag)) for tag in VERSIONS} | {"lxml": metadata.version("lxml"), "python": sys.version.split()[0]}


def not_ready(p: Place) -> list[str]:
    """Why the run can't be approved. A filing that can't be had for good isn't a reason: it stays in the total."""
    if not p.manifest.exists():
        return ["the filings aren't downloaded yet"]
    with open(p.list, encoding="utf-8") as f:
        wanted = {r[k] for r in csv.DictReader(f) for k in ("accession", "prior_accession")}
    entries = heldout.read(p.manifest)
    out = [] if {x.get("accession") for x in entries} == wanted else ["the downloaded filings aren't exactly those on the approved list"]
    if any("server error" in x["problem"] for x in entries):
        out.append("a download stopped on a temporary SEC error. Run download-fair-filings.cmd again")
    return out


def approve(p: Place = FAIR) -> int:
    if p.file("approved.json").exists():
        raise SystemExit("REFUSED: the run is already approved")
    if wrong := not_ready(p):
        raise SystemExit("REFUSED: " + "; ".join(wrong))
    if heldout.git("status", "--porcelain"):
        raise SystemExit("REFUSED: some files aren't committed")
    for tag in VERSIONS:
        check5.prepare(tag)  # stops if a tag was moved
    for x in heldout.read(p.manifest):
        if x["problem"]:
            print(f"Note: {x['company']}, {x['role']}: {x['problem'][:150]}")
    heldout.save(p.file("approved.json"), {"approved": True, "approved_at": f"{datetime.now():%Y-%m-%d %H:%M}", "commit": heldout.git("rev-parse", "HEAD"), "fingerprints": fingerprints()})
    print("Approved. Nothing has run yet. Commit phase3/fair-approved.json, then start with: python -m phase3.fair run")
    return 0


def unchanged(p: Place) -> None:
    """Stops if a program, a list or a frozen version changed since the go-ahead."""
    if not p.real:
        return
    if not p.file("approved.json").exists() or heldout.git("status", "--porcelain", "--", str(p.file("approved.json"))):
        raise SystemExit("REFUSED: the project owner's go-ahead isn't there or isn't committed")
    old = heldout.read(p.file("approved.json"))["fingerprints"]
    names = [n for n in old if n not in (*VERSIONS, "lxml", "python")]
    if changed := heldout.differences(old, fingerprints(names)):
        raise SystemExit("REFUSED: changed since the go-ahead: " + ", ".join(changed))


# --- one filing ---
def draw(p: Place, company: dict) -> dict:
    """The planted errors, saved before any check runs: this year's lines, one from last year, and up to 12 more from last year."""
    from . import plant
    try:
        report, last_year = heldout_steps.reports(reader(p), company)
        plants, more = plant.draw(report, last_year, "statement"), check5.extra(report, last_year) if last_year else []
    except OURS:
        raise
    except Exception as e:
        return heldout_steps.about(company) | {"error": f"{type(e).__name__}: {e}", "plants": [], "extra": []}
    return heldout_steps.about(company) | {"plants": [asdict(x) for x in plants], "extra": [asdict(x) for x in more]}


def outcomes(report, last_year, before: list, p) -> dict[str, dict]:
    """What happened to one planted error, judged for each group of checks by itself."""
    from auditor.checks import Auditor
    from . import plant
    nothing = {"caught_by": "", "wrongly_explained": "", "wrong_place": ""}
    if not p.now:
        return {g: {"result": plant.NOTHING} | nothing for g in GROUPS}
    with plant.planted(report, p):
        try:
            after = Auditor(report, last_year).run()
        except OURS:
            raise
        except Exception as e:  # never counts as caught, and the report says how often it happened
            return {g: {"result": plant.MISSED, "crashed": f"{type(e).__name__}: {e}"} | nothing for g in GROUPS}
        return {g: plant.judge(replace(p, covered_by=" ".join(c for c in p.covered_by.split() if int(c) in numbers)),
                               [r for r in before if r.number in numbers], [r for r in after if r.number in numbers]) for g, numbers in GROUPS.items()}


def check(p: Place, company: dict) -> dict:
    from auditor.checks import Auditor
    from . import plant
    from .tune import results_of
    try:
        report, last_year = heldout_steps.reports(reader(p), company)
        before = Auditor(report, last_year).run()
    except OURS:
        raise
    except Exception as e:
        return heldout_steps.about(company) | {"error": f"{type(e).__name__}: {e}"}
    drawn = heldout.read(p.out / "plants" / f"{company['10-K']['accession']}.json")
    row = heldout_steps.about(company) | {"link": report.filing.doc_url, "prior_link": last_year.filing.doc_url if last_year else "",
                                          "statements": [s.kind for s in report.statements], "results": results_of(before)}
    for kind in ("plants", "extra"):
        row[kind] = [x | {"outcomes": outcomes(report, last_year, before, plant.Plant(**x))} for x in drawn[kind]]
    return row


def one(job: tuple) -> str:
    p, step, company = job
    started = time.time()
    row = draw(p, company) if step == "plants" else check(p, company)
    heldout.save(p.out / step / f"{row['accession']}.json", row)
    return f"{row['company'][:40]}: {row.get('error') or str(len(row['plants']) + len(row['extra'])) + ' planted errors'}, {time.time() - started:.0f} s"


# --- the run ---
def step(p: Place, name: str) -> int:
    """In its own process, because each step uses another frozen version. The planted errors are drawn with the main version's reading of a filing."""
    left = [c for c in companies(p) if not (p.out / name / f"{c['10-K']['accession']}.json").exists()]
    with ProcessPoolExecutor(WORKERS, initializer=check5.start, initargs=(MAIN if name == "plants" else name,)) as pool:
        running = [pool.submit(one, (p, name, c)) for c in left]
        for n, done in enumerate(as_completed(running), 1):
            try:
                print(f"{n}/{len(left)} {done.result()}", flush=True)
            except BaseException:
                pool.shutdown(cancel_futures=True)
                raise
    return 0


def run(p: Place) -> int:
    unchanged(p)
    if p.real and turns.near_nine():
        raise SystemExit("REFUSED: the daily forecast runs around 9:00 AM. Start after 9:30")
    accessions = [c["10-K"]["accession"] for c in companies(p)]
    record = {"set": p.set, "versions": list(VERSIONS), "filings": accessions}
    with heldout.only_one(p.out):
        file = p.out / "run.json"
        if file.exists():
            if {k: heldout.read(file)[k] for k in record} != record:
                raise SystemExit("REFUSED: another run was started here with other filings")
        else:
            heldout.save(file, record | {"started": f"{datetime.now():%Y-%m-%d %H:%M}", "commit": heldout.git("rev-parse", "HEAD")})
        for tag in VERSIONS:
            check5.prepare(tag)
        with open(p.out / "log.txt", "a", encoding="utf-8") as log:
            for name in STEPS:
                text = f"== {datetime.now():%Y-%m-%d %H:%M:%S} {name}"
                print(text, file=log, flush=True)
                print(text, flush=True)
                done = subprocess.run([sys.executable, "-X", "utf8", "-m", "phase3.fair", "step", name, *([] if p.real else ["practice"])], cwd=ROOT,
                                      stdout=log, stderr=subprocess.STDOUT, env=os.environ | {"PYTHONUTF8": "1"})
                if done.returncode:
                    print(f"STOPPED in {name}. Finished filings are saved. See {p.out / 'log.txt'}, then run this again to continue", flush=True)
                    return 1
        unchanged(p)
        seal(p, accessions)
    return 0


def seal(p: Place, accessions: list[str]) -> str:
    """The fingerprint of every result. It is made once, and has to be committed before a flag is judged."""
    names = sorted(["run.json", *(f"{s}/{a}.json" for s in STEPS for a in accessions)])
    if lost := [n for n in names if not (p.out / n).exists()]:
        raise SystemExit(f"Not finished: {len(lost)} results are missing, such as {lost[0]}")
    files = {n: heldout.sha((p.out / n).read_bytes()) for n in names}
    whole, path = heldout.sha("\n".join(f"{v}  {k}" for k, v in files.items()).encode()), p.file("fingerprint.json")
    if path.exists() and heldout.read(path)["all"] != whole:
        raise SystemExit("STOPPED: the saved results no longer match their fingerprint")
    if not path.exists():
        heldout.save(path, {"made": f"{datetime.now():%Y-%m-%d %H:%M}", "files": files, "all": whole})
    print(f"All results are saved. Fingerprint: {whole}", flush=True)
    return whole


def main(words: list[str]) -> int:
    p, words = place(words)
    if words == ["approve"] and p.real:
        return approve()
    if words == ["run"]:
        return run(p)
    if len(words) == 2 and words[0] == "step" and words[1] in STEPS:
        return step(p, words[1])
    raise SystemExit("Use: python -m phase3.fair approve | run [practice]")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
