"""The one-time held-out run (PHASE3.md, sections 5 and 7).

    python -m phase3.heldout approve      the project owner's go-ahead. Writes phase3/heldout-approved.json and runs nothing
    python -m phase3.heldout run          starts the run once, or continues it where it stopped
    python -m phase3.heldout dry FOLDER   the same code on three TUNING filings, with a made-up AI and made-up DQC findings

No held-out filing can be opened before `approve`. The steps run one after another, each in its own process that uses the frozen
checks from their tags, so the AI and DQC never run together. Every step gives way to the 9:00 AM forecast. Nothing is scored here.

Saved results
-------------
Everything is JSON in data/phase3/heldout/<step>/<accession>.json, one file for each filing, named after the original 10-K's accession
number with dashes. A file exists only when that filing is finished in that step. `partial/` and `frozen/` are working folders.

"Main" filings are the 108 with no known corrections (set "held-out"). "Corrected" ones are the 40 in set "held-out, corrected".
Every file has "set", "company" and "accession". Numbers inside plants are text, exactly as in phase3/plants-tuning.csv.

plants/          main filings. Drawn and saved before any check runs.
    {"plants": [PLANT, ...], "dqc_statement": "balance" | "income" | "cashflow" | ""}
    PLANT = {"accession", "statement", "concept", "label", "fact_id", "kind", "was", "now", "covered_by"} (phase3.plant.Plant)
    Up to 3 lines (one a statement) x 7 kinds, plus one "prior year 5%". "now" is empty when rounding left the number as it was.
    The line DQC and the AI get is the one in `dqc_statement`: its plants are those with that "statement" and a kind other than
    "prior year 5%".
    If the filing couldn't be read: {"error": "...", "plants": [], "dqc_statement": ""}

groups/          corrected filings. Could the checks have seen the correction? Decided by phase3/groups.py before any check runs.
    {"label", "changed_only_before_notice", "group": "within" | "outside" | "couldn't check" | "", "why"}
    "label" is the one locked in phase3/labels.csv. "group" is empty unless it is a real correction.

checks-v1/, checks-v2/, checks-v3/          main and corrected filings. The same row as in data/phase3/tuning/checks-v3.json.
    {"link", "prior_link", "statements": ["balance", ...],
     "results": [{"check": 1, "label", "summary", "tests": [{"name", "label", "note", "period", "printed", "difference", "parts": [[label, number]]}]}],
     "plants": [PLANT + {"result", "caught_by", "wrongly_explained", "wrong_place"}, ...]}
    "tests" leaves out the ones that passed; "summary" has the count. "prior_link" is last year's 10-K, or "" if there is none.
    "plants" is in main filings only, in the same order as plants/. If the filing couldn't be read there is "error" instead of all of these.

ai/          the filings in phase3/ai-heldout.csv.
    {"mode": "thinking", "engine", "unchanged": ANSWER,
     "errors": [{"wanted_kind", "kind", "changed", "concept", "plant": PLANT, "planted": ANSWER, "result": "Caught" | "Missed" | "Couldn't check"}]}
    ANSWER = {"line", "problem", "said", "thoughts", "thought_tokens", "cut_off", "prompt_tokens", "seconds"} (phase3.ai_retry.ask)
    "wanted_kind" is the kind in the list, "kind" the one used (the next one, if rounding left the number unchanged). Normally two errors.
    A false alarm is a "line" in "unchanged". If the filing couldn't be read there is "error", and "errors" is empty.

dqc-unchanged/ (main) and dqc-corrected/          all rules. The same as phase3.dqc_tune saves:
    {"plant": null, "year", "findings": [{"rule", "level", "message"}], "rules_that_failed": [...], "seconds"}
    or "could_not_run": "why" instead of year, findings and rules_that_failed.

dqc-planted/          main filings, number-comparing rules only.
    {"copies": [COPY, ...]} with one COPY for each of the 7 kinds, in order.
    COPY = the same as in dqc-unchanged, with "plant": PLANT. If rounding left the number unchanged nothing ran:
    {"plant": PLANT, "nothing_planted": true}. "copies" is empty if plants/ has an error for that filing.

run.json          what ran: {"started", "commit", "fingerprints", "engine", "dry_run", "filings": {"main": [accessions], "corrected": [...], "ai": [...]}}
                  A copy is kept as phase3/heldout-started.json, so the run can't be started again even if data/ is lost.

phase3/heldout-fingerprint.json          written when every file above exists, to be committed before any flag is judged:
    {"made", "commit", "files": {"checks-v3/<accession>.json": sha256, ...}, "all": sha256 of the sorted "<sha256>  <name>" lines}
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path

import psutil

from . import frozen, turns  # nothing here may load the working copy of the checks

ROOT, HERE = frozen.ROOT, Path(__file__).resolve().parent
OUT, MANIFEST, TOOLS = ROOT / "data" / "phase3" / "heldout", ROOT / "data" / "phase3" / "filings.json", ROOT / "data" / "tools"
APPROVED, STARTED, FINGERPRINT = "heldout-approved.json", "heldout-started.json", "heldout-fingerprint.json"
STEPS = {"plants": "main", "groups": "corrected", "checks-v1": "both", "checks-v2": "both", "checks-v3": "both", "ai": "ai", "dqc-unchanged": "main",
         "dqc-corrected": "corrected", "dqc-planted": "main"}
SIZES = {"main": 108, "corrected": 40, "ai": 28}
HOURS = 96  # the longest a step may take, with its pauses
DQC_YEARS = (2023, 2024, 2025, 2026)  # every edition the rules have, because a corrected filing can be newer than 2024
PAUSED = 75  # a step's exit code when it stopped for the forecast
# Everything the run uses. A test checks that no phase3 module is left out.
CODE = ("__init__", "ai", "ai_heldout", "ai_retry", "choose", "dqc_score", "dqc_tune", "draw", "false_alarms", "filing_list", "filings", "frozen", "groups", "heldout", "heldout_files", "heldout_judge", "heldout_score", "heldout_steps", "heldout_watch",
        "plant", "tune", "turns")
LISTS = ("ai-heldout.csv", "ai-setup.json", "companies.csv", "corrected.csv", "dqc-number-rules.csv", "frozen.json", "labels.csv")


def git(*command: str) -> str:
    return subprocess.run(["git", *command], cwd=ROOT, capture_output=True, text=True, check=True).stdout.rstrip()


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, value) -> None:
    """All or nothing, so a crash or a power cut can't leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".tmp")
    with open(part, "w", encoding="utf-8") as f:
        f.write(json.dumps(value, indent=1, ensure_ascii=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def fingerprints() -> dict[str, str]:
    """What must stay the same from the approval to the last result. Line endings don't count."""
    files = [HERE / f"{n}.py" for n in CODE] + [HERE / n for n in LISTS] + [ROOT / "requirements.txt", MANIFEST]
    files += [TOOLS / kind / f"{name}-{year}.zip" for year in DQC_YEARS for kind, name in (("rules", "dqc-us"), ("packages", "us-gaap"), ("packages", "srt"))]
    out = {f.relative_to(ROOT).as_posix(): sha(f.read_bytes().replace(b"\r\n", b"\n")) if f.exists() else "missing" for f in files}
    for tag in frozen.VERSIONS:
        out[tag] = frozen.digest(frozen.tagged(tag))
    for package in ("arelle-release", "lxml"):
        out[package] = metadata.version(package)
    return out | {"python": sys.version.split()[0]}


def problems(found: dict[str, str]) -> list[str]:
    """What is wrong with the frozen versions, before anything can start."""
    out = [f"{n} is missing" for n, v in found.items() if v == "missing"]
    out += [f"{tag} isn't the version that was frozen" for tag, v in read(frozen.LOCK).items() if found.get(tag) != v]
    setup = read(HERE / "ai-setup.json")
    if sha(setup["prompt"].encode()) != setup["prompt_sha256"]:
        out.append("The AI's locked prompt doesn't match its own fingerprint")
    return out


def differences(old: dict[str, str], new: dict[str, str]) -> list[str]:
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def companies(group: str, manifest: Path | None = None) -> list[dict]:
    """One entry per company of "held-out" or "tuning", with its filings by role: the same shape as phase3.tune.tuning()."""
    found: dict[tuple, dict] = {}
    for x in read(manifest or MANIFEST):
        if x["set"] in (group, f"{group}, corrected"):
            found.setdefault((x["set"], x["company"]), {"set": x["set"], "company": x["company"]})[x["role"]] = x
    return list(found.values())


def ai_list() -> list[dict]:
    with open(HERE / "ai-heldout.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def approve(records: Path = HERE, out: Path = OUT) -> int:
    """Only for the project owner. It opens no filing."""
    if (records / STARTED).exists() or (out / "run.json").exists():
        raise SystemExit("REFUSED: the held-out run was already started")
    changed = [line for line in git("status", "--porcelain").splitlines() if not line.endswith(f"phase3/{APPROVED}")]
    if changed:
        raise SystemExit("REFUSED: these files aren't committed:\n" + "\n".join(changed))
    found = fingerprints()
    if wrong := problems(found):
        raise SystemExit("REFUSED: " + "; ".join(wrong))
    lost = [x for c in companies("held-out") for x in c.values() if isinstance(x, dict) and x.get("problem")]
    for x in lost:
        print(f"Note: {x['company']}, {x['role']}: {x['problem'][:150]}")
    if any("server error" in x["problem"] for x in lost):
        raise SystemExit("REFUSED: a download stopped on a temporary SEC error. Run download-phase3-filings.cmd again first")
    save(records / APPROVED, {"approved": True, "approved_at": f"{datetime.now():%Y-%m-%d %H:%M}", "commit": git("rev-parse", "HEAD"), "fingerprints": found})
    print(f"Approved. Nothing has run yet. Commit phase3/{APPROVED}, then start with: python -m phase3.heldout run")
    return 0


def begin(records: Path, out: Path, filings: dict[str, list[str]], engine, dry: bool = False) -> dict:
    """Start the run once, or continue it. Refuses if anything changed since the approval."""
    if not (records / APPROVED).exists():
        raise SystemExit("REFUSED: the held-out run hasn't been approved")
    approval, now = read(records / APPROVED), fingerprints()
    if not approval.get("approved") and not dry:
        raise SystemExit("REFUSED: this file only allows a dry run")
    if changed := differences(approval["fingerprints"], now):
        raise SystemExit("REFUSED: changed since the approval: " + ", ".join(changed))
    if wrong := problems(now):
        raise SystemExit("REFUSED: " + "; ".join(wrong))
    setup, found = read(HERE / "ai-setup.json"), engine()
    if found != setup["engine"]:
        raise SystemExit(f"REFUSED: the AI engine is {found}, but {setup['engine']} was locked")
    run, copy = out / "run.json", records / STARTED
    if run.exists() and copy.exists():
        old = read(run)
        if old != read(copy) or old["filings"] != filings or old["dry_run"] != dry or differences(old["fingerprints"], now):
            raise SystemExit("REFUSED: this isn't the run that was started")
        print(f"Continuing the run started {old['started']} at commit {old['commit'][:7]}", flush=True)
        return old
    if run.exists() or copy.exists() or (out.exists() and any((out / s).exists() for s in STEPS)):
        raise SystemExit("REFUSED: the run was already started, but its record or results are missing. It can't start again from the beginning")
    record = {"started": f"{datetime.now():%Y-%m-%d %H:%M}", "commit": git("rev-parse", "HEAD"), "approved_commit": approval["commit"],
              "fingerprints": now, "engine": found, "dry_run": dry, "filings": filings}
    save(copy, record)
    save(run, record)
    print(f"Started at commit {record['commit'][:7]}", flush=True)
    return record


def same_since_start(records: Path = HERE) -> None:
    """The judging and the scoring were locked with everything else when the run started."""
    if not (records / STARTED).exists():
        raise SystemExit("REFUSED: the held-out run hasn't been started")
    if changed := differences(read(records / STARTED)["fingerprints"], fingerprints()):
        raise SystemExit("REFUSED: changed since the run started: " + ", ".join(changed))


def expected(record: dict, step: str) -> list[str]:
    lists, which = record["filings"], STEPS[step]
    return lists["main"] + lists["corrected"] if which == "both" else lists[which]


def missing(record: dict, out: Path) -> list[str]:
    return [f"{step}/{a}.json" for step in STEPS for a in expected(record, step) if not (out / step / f"{a}.json").exists()]


def in_own_process(step: str, out: Path) -> int:
    code = subprocess.run([sys.executable, "-X", "utf8", "-u", "-m", "phase3.heldout_steps", step, str(out)], cwd=ROOT).returncode
    if code == PAUSED:
        raise turns.Yield(f"{step} isn't finished")
    if code:
        raise SystemExit(f"STOPPED in {step}. Finished filings are saved. Start `run` again to continue")
    return 0


def work_through(record: dict, out: Path, do=in_own_process, until_done=turns.until_done) -> None:
    for step in STEPS:
        if all((out / step / f"{a}.json").exists() for a in expected(record, step)):
            continue
        print(f"== {step}, waiting since {datetime.now():%a %H:%M}", flush=True)
        until_done(lambda: do(step, out), HOURS * 60)
        print(f"== {step} finished {datetime.now():%a %H:%M}", flush=True)


def seal(record: dict, out: Path, records: Path) -> dict:
    """The fingerprint of the results. It is made once; afterwards the results are only compared with it."""
    if lost := missing(record, out):
        raise SystemExit(f"Not finished: {len(lost)} results are missing, such as {lost[0]}")
    names = ["run.json", *(f"{step}/{a}.json" for step in STEPS for a in expected(record, step))]
    files = {n: sha((out / n).read_bytes()) for n in sorted(names)}
    whole = sha("\n".join(f"{v}  {k}" for k, v in files.items()).encode())
    path = records / FINGERPRINT
    if path.exists():
        if read(path)["all"] != whole:
            raise SystemExit("STOPPED: the saved results no longer match their fingerprint")
        print("The results match their fingerprint", flush=True)
        return read(path)
    sealed = {"made": f"{datetime.now():%Y-%m-%d %H:%M}", "commit": record["commit"], "files": files, "all": whole}
    save(path, sealed)
    print(f"All results are saved. Commit phase3/{path.name} before judging any flag. Fingerprint: {whole}", flush=True)
    return sealed


class only_one:
    """Keeps a second copy of the runner from starting while one is running."""

    def __init__(self, out: Path):
        self.file = out.with_name(out.name + ".running")

    def __enter__(self):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        if self.file.exists():
            pid, born = self.file.read_text().split()
            if psutil.pid_exists(int(pid)) and str(psutil.Process(int(pid)).create_time()) == born:
                raise SystemExit("REFUSED: the held-out run is already running")
        self.file.write_text(f"{os.getpid()} {psutil.Process().create_time()}")

    def __exit__(self, *_):
        self.file.unlink(missing_ok=True)


def busy() -> bool:
    """Is the tuning, or a step left over from a runner that was killed, still using Arelle or the model?"""
    heavy = {"phase3.lineup", "phase3.dqc_tune", "phase3.ai", "phase3.ai_retry", "phase3.heldout_steps"}
    commands = [p.info["cmdline"] or [] for p in psutil.process_iter(["cmdline"])]
    return any(heavy & set(c) or any("arellecmdline" in word.lower() for word in c[:2]) for c in commands)


def run() -> int:
    if not (HERE / APPROVED).exists():  # before the list of held-out filings is even read
        raise SystemExit("REFUSED: the held-out run hasn't been approved")
    found = companies("held-out")
    filings = {"main": [c["10-K"]["accession"] for c in found if c["set"] == "held-out"],
               "corrected": [c["10-K"]["accession"] for c in found if c["set"] != "held-out"], "ai": [r["accession"] for r in ai_list()]}
    if {k: len(set(v)) for k, v in filings.items()} != SIZES or set(filings["ai"]) - set(filings["main"]):
        raise SystemExit("REFUSED: the lists don't hold 108, 40 and 28 held-out filings")
    with only_one(OUT):
        turns.check()  # not around the forecast
        if busy():
            raise SystemExit("REFUSED: a tuning run, an earlier step or Arelle is still running. They use the same memory and the same files")
        record = begin(HERE, OUT, filings, turns.engine)
        work_through(record, OUT)
        seal(record, OUT, HERE)
    return 0


def dry(folder: Path, chosen: tuple[str, ...] = ()) -> int:
    """The whole run on two main tuning filings and a corrected one, compared with the tuning results. All files go to `folder`."""
    folder = folder.resolve()
    out, records = folder / "heldout", folder / "records"
    if ROOT in (folder, *folder.parents):
        raise SystemExit("REFUSED: a dry run needs a folder outside the project")
    found = companies("tuning")
    if chosen:
        found = [c for c in found if c["10-K"]["accession"] in chosen]
    main = [c["10-K"]["accession"] for c in found if c["set"] == "tuning"][:2]
    filings = {"main": main, "corrected": [c["10-K"]["accession"] for c in found if c["set"] != "tuning"][:1], "ai": main}
    if not (records / APPROVED).exists():
        save(records / APPROVED, {"approved": False, "dry_run": True, "commit": git("rev-parse", "HEAD"), "fingerprints": fingerprints()})
    with only_one(out):
        record = begin(records, out, filings, lambda: read(HERE / "ai-setup.json")["engine"], dry=True)
        work_through(record, out, until_done=lambda work, minutes: work())
        seal(record, out, records)
    return compare(record, out)


def compare(record: dict, out: Path) -> int:
    """The dry run's checks against the saved tuning results, planted errors included."""
    bad = 0
    with open(HERE / "groups-tuning.csv", encoding="utf-8") as f:
        grouped = {g["company"]: g for g in csv.DictReader(f)}
    for a in expected(record, "groups"):
        new = read(out / "groups" / f"{a}.json")
        same = all(new[k] == grouped[new["company"]][k] for k in ("label", "changed_only_before_notice", "group", "why"))
        bad += not same
        print(f"group     {new['company'][:30]:30} {'same' if same else 'DIFFERENT'}: {new['group'] or new['why']}", flush=True)
    for tag in frozen.VERSIONS:
        saved = {r.get("accession"): r for r in read(ROOT / "data" / "phase3" / "tuning" / f"{tag}.json")["rows"]}
        for a in expected(record, tag):
            new, old = read(out / tag / f"{a}.json"), saved[a]
            plants = [p for p in new.get("plants", []) if p in old.get("plants", [])]
            same = all(new[k] == old[k] for k in ("link", "statements", "results")) and len(plants) == len(old.get("plants", []))
            bad += not same
            print(f"{tag} {new['company'][:30]:30} {'same' if same else 'DIFFERENT'}: {len(new['results'])} checks, "
                  f"{len(plants)} of {len(old.get('plants', []))} saved plants, {len(new.get('plants', []))} drawn", flush=True)
    return int(bad > 0)


def main(words: list[str]) -> int:
    if words == ["approve"]:
        return approve()
    if words == ["run"]:
        return run()
    if len(words) >= 2 and words[0] == "dry":
        return dry(Path(words[1]), tuple(words[2:]))
    raise SystemExit("Use: python -m phase3.heldout approve | run | dry FOLDER")


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except turns.Yield as e:
        sys.exit(f"Stopped: {e}")
