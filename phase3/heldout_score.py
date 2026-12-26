"""Counts the held-out results and writes the report, by the rules fixed in PHASE3.md (sections 3 to 6 and "False alarms, two ways").

    python -m phase3.heldout_score            the held-out run, after its fingerprint is committed
    python -m phase3.heldout_score tuning FOLDER     a rehearsal on the saved tuning results, written to that folder

It writes a text file and a Markdown file with the same tables. It changes no result, and the count before judging never needs a label.
What the runner saves and where is known only to `held_out()`; `tuning()` reads the tuning results into the same shape.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cache
from math import comb
from pathlib import Path

import numpy as np
from lxml import etree

from auditor.edgar import DATA, ROOT
from auditor.statements import load

from . import dqc_score, plant
from .ai import feeds
from .choose import HERE
from .false_alarms import CANT_TELL, CHANGED, CONTRADICT, REAL, compared, flags, judged, key, kind_of
from .plant import CANT, CAUGHT, KINDS, MISSED, NOTHING, PRIOR

WARNING = ("This sample does not represent the average public company. It takes equal numbers from each industry and size, "
           "so every result describes these filings only.")
CHECKS = ("checks-v1", "checks-v2", "checks-v3")
MAIN, DQC, DQC_ALL, AI = CHECKS[-1], "DQC, number rules", "DQC, all rules", "AI only"
COMBINED, COMBINED_ALL = "Combined, number rules", "Combined, all rules"
FLAGGED, QUIET, NO_ANSWER, NOT_RUN = "flagged", "not flagged", "no answer", "couldn't run"
NOT_GROUPED = "not grouped yet"
TIMES = 10_000
SIZES = (("under 0.75%", "0.0075"), ("0.75% to 3%", "0.03"), ("3% to 10%", "0.1"), ("10% to 50%", "0.5"), ("50% or more", "Infinity"))
FROM_ZERO = "was zero"


# --- the results, whatever run they come from ---
@dataclass
class Run:
    title: str
    companies: dict[str, dict]  # accession -> company, industry, size, group. The filings with no known corrections
    checks: dict[str, dict[str, dict]]  # version -> accession -> row, as phase3.tune saves it
    corrected: list[dict]  # company, accession, label, changed_only_before_notice, group, why
    corrected_checks: dict[str, dict[str, dict]]
    plants: list[dict]  # every error drawn, before any version ran
    dqc: dict[str, dict]  # accession -> all rules on the unchanged filing
    dqc_copies: list[dict]  # one planted error each
    dqc_corrected: dict[str, dict]
    ai: dict[str, dict]  # accession -> {"unchanged", "errors"} or {"error"}
    edgar: object = None  # opens only this run's filings
    filings: dict[str, dict] = field(default_factory=dict)  # accession -> that company's filings by role


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def folder(path: Path) -> dict[str, dict]:
    return {f.stem: read(f) for f in sorted(path.glob("*.json"))}


def rows_of(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def chosen_companies(accessions) -> dict[str, dict]:
    wanted = set(accessions)
    return {r["accession"]: {"company": r["company"], "industry": r["industry"], "size": r["size"], "group": (r["industry"], r["filled_group"])}
            for r in rows_of(HERE / "companies.csv") if r["accession"] in wanted}


def corrected_filings(accessions, groups: dict[str, dict]) -> list[dict]:
    """The labels were locked before any check ran, and so were the groups (within or outside what the checks test)."""
    out = []
    for r in rows_of(HERE / "labels.csv"):
        if (a := r["original"]) in set(accessions):
            found = groups.get(a, {"group": NOT_GROUPED if r["label"] == "real correction" else "", "why": ""})
            out.append({"company": r["company"], "accession": a, "label": r["label"], "changed_only_before_notice": r["changed_only_before_notice"],
                        "group": found["group"], "why": found["why"]})
    return out


def held_out(out: Path, companies: list[dict], edgar=None) -> Run:
    """The layout described at the top of phase3/heldout.py."""
    lists = read(out / "run.json")["filings"]

    def pick(step, which):  # only filings on the run's own list, so a stray file can't be counted
        return {a: read(out / step / f"{a}.json") for a in lists[which] if (out / step / f"{a}.json").exists()}
    return Run("held-out set", chosen_companies(lists["main"]), {v: pick(v, "main") for v in CHECKS}, corrected_filings(lists["corrected"], pick("groups", "corrected")),
               {v: pick(v, "corrected") for v in CHECKS}, [p for r in pick("plants", "main").values() for p in r["plants"]], pick("dqc-unchanged", "main"),
               [c for r in pick("dqc-planted", "main").values() for c in r["copies"]], pick("dqc-corrected", "corrected"), pick("ai", "ai"), edgar,
               {c["10-K"]["accession"]: c for c in companies})


def tuning() -> Run:
    from . import tune
    companies = tune.tuning()
    by_set = {s: [c["10-K"]["accession"] for c in companies if c["set"] == s] for s in ("tuning", "tuning, corrected")}
    name = {c["company"]: c["10-K"]["accession"] for c in companies}
    rows = {v: {name[r["company"]]: r for r in read(tune.OUT / f"{v}.json")["rows"]} for v in CHECKS}
    plants = rows_of(tune.PLANTS)
    ai, retry = {}, DATA / "phase3" / "ai" / "retry.json"
    for r in read(retry)["rows"] if retry.exists() else []:
        if r["mode"] == read(HERE / "ai-setup.json")["locked_mode"]:
            a = name[r["company"]]
            p = next(p for p in plants if (p["accession"], p["kind"]) == (a, r["kind"]))
            ai[a] = {"unchanged": r["unchanged"], "errors": [{"plant": p, "planted": r["planted"], "result": r["result"]}]}
    dqc = DATA / "phase3" / "dqc"
    copies = folder(dqc / "numbers") or folder(dqc / "copies")
    return Run("tuning set (a rehearsal: the checks were adjusted on these filings)", chosen_companies(by_set["tuning"]),
               {v: {a: rows[v][a] for a in by_set["tuning"]} for v in CHECKS}, corrected_filings(by_set["tuning, corrected"], {name[g["company"]]: g for g in rows_of(HERE / "groups-tuning.csv")}),
               {v: {a: rows[v][a] for a in by_set["tuning, corrected"]} for v in CHECKS}, plants, folder(dqc / "unchanged"), list(copies.values()),
               folder(dqc / "corrected"), ai, tune.TuningOnly(), {c["10-K"]["accession"]: c for c in companies})


def git(*command: str, root: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *command], cwd=root, capture_output=True, text=True)


def sealed(out: Path, fingerprint: Path, root: Path = ROOT) -> str:
    """Stops unless the results' fingerprint is committed and still matches every saved file."""
    if not fingerprint.exists():
        raise SystemExit(f"REFUSED: {fingerprint.name} doesn't exist. The held-out results aren't finished")
    name = fingerprint.relative_to(root).as_posix()
    if git("ls-files", "--error-unmatch", name, root=root).returncode or git("diff", "--quiet", "HEAD", "--", name, root=root).returncode:
        raise SystemExit(f"REFUSED: {fingerprint.name} isn't committed")
    saved = read(fingerprint)
    for n, sha in saved["files"].items():
        if not (out / n).exists() or hashlib.sha256((out / n).read_bytes()).hexdigest() != sha:
            raise SystemExit(f"STOPPED: {n} no longer matches the fingerprint")
    if hashlib.sha256("\n".join(f"{v}  {k}" for k, v in sorted(saved["files"].items())).encode()).hexdigest() != saved["all"]:
        raise SystemExit("STOPPED: the fingerprint file was changed")
    return saved["all"]


def same_checks() -> None:
    """Statements are read here with the working copy of the checks, so it has to be the frozen version."""
    if git("diff", "--quiet", MAIN, "--", "auditor").returncode or git("status", "--porcelain", "--", "auditor").stdout.strip():
        raise SystemExit(f"STOPPED: the files in auditor/ aren't those of {MAIN}")


# --- error margins, by company ---
def exact(k: int, n: int) -> tuple[float, float]:
    """The exact 95% range (Clopper-Pearson) for k out of n."""
    def at_most(k, p):
        return sum(comb(n, i) * p**i * (1 - p)**(n - i) for i in range(k + 1))

    def solve(rises):
        low, high = 0.0, 1.0
        for _ in range(60):
            middle = (low + high) / 2
            low, high = (low, middle) if rises(middle) else (middle, high)
        return low
    return (0.0 if k == 0 else solve(lambda p: 1 - at_most(k - 1, p) >= 0.025), 1.0 if k == n else solve(lambda p: at_most(k, p) <= 0.025))


@dataclass(frozen=True)
class Share:
    top: float
    bottom: int
    low: float | None = None
    high: float | None = None
    note: str = ""

    @property
    def value(self) -> float | None:
        return self.top / self.bottom if self.bottom else None

    def range(self, show=None) -> str:
        return self.note if self.low is None else f"{(show or percent)(self.low)} to {(show or percent)(self.high)}"


def percent(x: float) -> str:
    return f"{100 * x:.1f}".removesuffix(".0") + "%"


class Resampler:
    """Draws whole companies with replacement within their groups. Every measure uses the same draws, so versions can be compared."""

    def __init__(self, groups: dict[str, tuple], times: int = TIMES):
        self.place = {a: i for i, a in enumerate(sorted(groups))}
        members = defaultdict(list)
        for a in self.place:
            members[groups[a]].append(self.place[a])
        # One company can't vary within its own group, so companies alone in theirs are drawn together.
        alone = sorted(m[0] for m in members.values() if len(m) == 1)
        together = [members[g] for g in sorted(members) if len(members[g]) > 1]
        if len(alone) == 1 and together:
            together[0] = together[0] + alone
        elif alone:
            together.append(alone)
        self.alone = len(alone)
        rng = np.random.default_rng(int(plant.SEED, 16))
        self.draws = np.concatenate([np.array(m)[rng.integers(len(m), size=(times, len(m)))] for m in together], axis=1) if together else None

    def sums(self, counts: dict[str, int]) -> np.ndarray:
        each = np.zeros(len(self.place))
        for a, n in counts.items():
            each[self.place[a]] = n
        return each[self.draws].sum(axis=1)

    def share(self, top: dict[str, int], bottom: dict[str, int], per: int = 1) -> Share:
        """top / bottom with its range. If it is all or nothing, the exact range for that many companies."""
        k, n, companies = sum(top.values()), sum(bottom.values()), sum(v > 0 for v in bottom.values())
        if not n:
            return Share(per * k, n, note="nothing to count")
        if per == 1 and k in (0, n):
            return Share(k, n, *exact(companies if k else 0, companies))
        if not k:
            return Share(0, n, note="none, so no range")
        a, b = self.sums(top), self.sums(bottom)
        low, high = np.percentile(per * a[b > 0] / b[b > 0], (2.5, 97.5))
        return Share(per * k, n, float(low), float(high)) if low < high else Share(per * k, n, note="the same in every draw, so no range")

    def difference(self, one: dict[str, int], other: dict[str, int], bottom: dict[str, int]) -> Share:
        """How much more often `one` does it than `other`, on the same companies in every draw."""
        gap = {a: one.get(a, 0) - other.get(a, 0) for a in bottom}
        k, n, companies = sum(gap.values()), sum(bottom.values()), sum(v > 0 for v in bottom.values())
        if not n:
            return Share(k, n, note="nothing to count")
        if not any(gap.values()):
            return Share(0, n, note=f"the same in every filing (up to {percent(exact(0, companies)[1])} of companies could differ)")
        b = self.sums(bottom)
        low, high = np.percentile(self.sums(gap)[b > 0] / b[b > 0], (2.5, 97.5))
        return Share(k, n, float(low), float(high)) if low < high else Share(k, n, note="the same difference in every draw, so no range")


# --- what each version did ---
@dataclass
class Version:
    name: str
    filings: dict[str, str]  # accession -> what happened to the unchanged filing
    errors: dict[tuple, dict]  # (accession, statement, kind) -> the plant with its result


def error_key(p: dict) -> tuple:
    return p["accession"], p["statement"], p["kind"]


def outcome(p: dict, result: str, explained: str = "", wrong_place: str = "", ran: bool = True) -> dict:
    return {k: p[k] for k in plant.Plant.__dataclass_fields__} | {"result": result, "wrongly_explained": explained, "wrong_place": wrong_place, "ran": ran}


def by_checks(run: Run, name: str) -> Version:
    rows = run.checks[name]
    state = {a: NOT_RUN if "error" in rows.get(a, {"error": ""}) else FLAGGED if any(x["label"] == "Needs review" for x in rows[a]["results"]) else QUIET
             for a in run.companies}
    done = {error_key(p): p for r in rows.values() for p in r.get("plants", [])}
    errors = {}
    for p in run.plants:  # an error a version has no result for stays in the total
        got = done.get(error_key(p), {"result": CANT if p["now"] else NOTHING, "wrongly_explained": "", "wrong_place": ""})
        errors[error_key(p)] = outcome(p, got["result"], got["wrongly_explained"], got["wrong_place"])
    return Version(name, state, errors)


@cache
def standard_labels(year: int) -> dict[str, str]:
    """The taxonomy's own name for each tag. Some DQC messages use it in place of the tag."""
    path = DATA / "tools" / "packages" / f"us-gaap-{year}.zip"
    if not path.exists():
        return {}
    out, xlink = {}, "{http://www.w3.org/1999/xlink}"
    with zipfile.ZipFile(path) as z, z.open(next(n for n in z.namelist() if n.endswith(f"us-gaap-lab-{year}.xml"))) as f:
        for _, el in etree.iterparse(f, tag="{*}label", resolve_entities=False, no_network=True):
            if el.get(f"{xlink}role", "").endswith("/role/label"):
                out[el.get(f"{xlink}label").removeprefix("lab_").removesuffix("_label_en-US")] = el.text or ""
            el.clear()
    return out


def subject(finding: dict) -> tuple[str, tuple]:
    """What a finding is about: its rule and wording without the amounts, in any order. Dates stay."""
    rule, message = dqc_score.same(finding)
    words = [w for w in message.split() if not re.fullmatch(r"(list)?\(?-?\d[\d,]*(\.\d+)?[.,)]*", w)]
    return rule, tuple(sorted(w.strip(",:") for w in words))


def not_there_before(unchanged: list[dict], copy: list[dict]) -> list[dict]:
    """Findings the unchanged filing doesn't have. An old finding whose amounts changed with the planted error is still an old finding."""
    left, new = list(unchanged), copy
    for alike in (dqc_score.in_any_order, subject):
        old, rest = Counter(map(alike, left)), []
        for f in new:
            if old[alike(f)]:
                old[alike(f)] -= 1
                left.remove(next(x for x in left if alike(x) == alike(f)))
            else:
                rest.append(f)
        new = rest
    return new


def says(message: str, name: str, value: Decimal) -> bool:
    """The message gives both a line's name and its number."""
    numbers = re.findall(r"(?<![\w.,])-?\d[\d,]*(?:\.\d+)?", message)
    return bool(name and re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", message)) and any(Decimal(n.replace(",", "")) == value for n in numbers)


def names_line(report, p: dict, findings: list[dict], labels: dict[str, str]) -> bool:
    """A message names the changed line, or a total it feeds, with that line's number: by its tag or by the taxonomy's name for it."""
    lines = {p["concept"]: Decimal(p["now"])}
    st = next(s for s in report.statements if s.kind == p["statement"])
    for concept in feeds(report, p["statement"], p["concept"]) - {p["concept"]}:
        if fact := st.find(concept, 0):
            lines[concept] = fact.value
    return any(says(f["message"], name, value) for f in findings for concept, value in lines.items()
               for name in (concept.split("_", 1)[-1], labels.get(concept, "")))


def by_dqc(run: Run, report_of) -> tuple[Version, Version, dict]:
    """DQC with only its number-comparing rules, with all of them, and how many errors phase3.dqc_score alone would call caught."""
    ran = {a: r for a, r in run.dqc.items() if "findings" in r}
    numbers = {a: dqc_score.numbers_only(r["findings"]) for a, r in ran.items()}
    few = {a: NOT_RUN if a not in ran else FLAGGED if numbers[a] else QUIET for a in run.companies}
    every = {a: NOT_RUN if a not in ran else FLAGGED if ran[a]["findings"] else QUIET for a in run.companies}
    errors, other = {}, Counter()
    for c in run.dqc_copies:
        p = c["plant"]
        a, result, wrong = p["accession"], CANT, ""
        done = "findings" in c and p["accession"] in ran
        if c.get("nothing_planted") or not p["now"]:
            result = NOTHING
        elif done:
            copy = dqc_score.numbers_only(c["findings"])
            loose, new = dqc_score.new_findings(numbers[a], copy), not_there_before(numbers[a], copy)
            report = report_of(a) if loose else None
            hit = bool(new) and names_line(report, p, new, standard_labels(c.get("year", 0)))
            result, wrong = CAUGHT if hit else MISSED, "yes" if new and not hit else ""
            before = bool(loose) and dqc_score.caught(report, plant.Plant(**p), loose)
            other["caught by phase3.dqc_score"] += before
            other["only there"] += before and not hit
            other["only here"] += hit and not before
        errors[error_key(p)] = outcome(p, result, wrong_place=wrong, ran=done or result == NOTHING)
    return Version(DQC, few, errors), Version(DQC_ALL, every, errors), dict(other)


def couldnt_ask(answer: dict) -> bool:
    """The model never got to answer, for example because the statements were too long. An unreadable answer is something else: it did run."""
    return answer.get("problem", "").startswith("couldn't run")


def by_ai(run: Run) -> Version:
    state, errors = {}, {}
    for a, r in run.ai.items():
        first = r.get("unchanged", {})
        state[a] = NOT_RUN if "error" in r or couldnt_ask(first) else FLAGGED if first["line"] else NO_ANSWER if first["problem"] else QUIET
        for e in r.get("errors", []):
            line, wrong = e["planted"]["line"], ""
            if line and line != first["line"] and e["result"] == MISSED:
                wrong = "yes"
            errors[error_key(e["plant"])] = outcome(e["plant"], e["result"], wrong_place=wrong, ran=not couldnt_ask(e["planted"]))
    return Version(AI, state, errors)


def combine(name: str, mine: Version, dqc: Version) -> Version:
    """Flagged or caught if either one does. The AI can't change this."""
    state = {}
    for a in mine.filings:
        both = {mine.filings[a], dqc.filings[a]}
        state[a] = FLAGGED if FLAGGED in both else NOT_RUN if both == {NOT_RUN} else QUIET
    errors = {}
    for k, d in dqc.errors.items():
        m = mine.errors[k]
        found = {m["result"], d["result"]}
        result = NOTHING if NOTHING in found else CAUGHT if CAUGHT in found else MISSED if MISSED in found else CANT
        caught = result == CAUGHT
        errors[k] = outcome(m, result, "" if caught else m["wrongly_explained"], "" if caught else m["wrong_place"] or d["wrong_place"])
    return Version(name, state, errors)


def only(v: Version, filings: set[str], errors: set[tuple]) -> Version:
    return Version(v.name, {a: s for a, s in v.filings.items() if a in filings}, {k: e for k, e in v.errors.items() if k in errors})


# --- counting ---
def per_company(items, accession=lambda x: x["accession"]) -> dict[str, int]:
    return dict(Counter(map(accession, items)))


def seven(errors) -> list[dict]:
    return [e for e in errors if e["kind"] != PRIOR]


def covered(errors) -> list[dict]:
    return [e for e in errors if e["covered_by"]]


def size_of(e: dict) -> str:
    was, now = Decimal(e["was"]), Decimal(e["now"])
    if not was:
        return FROM_ZERO
    return next(name for name, limit in SIZES if abs(now - was) / abs(was) < Decimal(limit))


def counts(errors: list[dict]) -> dict:
    c, planted = Counter(e["result"] for e in errors), [e for e in errors if e["result"] != NOTHING]
    return {"planted": len(planted), "caught": c[CAUGHT], "missed": c[MISSED], "couldnt_check": c[CANT], "nothing": c[NOTHING],
            "explained": sum(bool(e["wrongly_explained"]) for e in planted), "math_only": sum(e["wrongly_explained"] == "math only" for e in planted),
            "wrong_place": sum(bool(e["wrong_place"]) for e in planted)}


def rate(errors: list[dict], sampler: Resampler) -> Share:
    planted = [e for e in errors if e["result"] != NOTHING]
    return sampler.share(per_company(e for e in planted if e["result"] == CAUGHT), per_company(planted))


def flag_list(rows: dict[str, dict]) -> list[dict]:
    """Every single flag of one version, with its filing."""
    return [f | {"accession": a} for a, r in rows.items() for f in flags([r])]


def after_judging(rows: dict[str, dict], label_of, sampler: Resampler, filings: int | None = None) -> dict:
    """The same counts as phase3.false_alarms, with margins. A flag nobody judged real is a false alarm, so "can't tell" is one."""
    found = flag_list(rows)
    real = [f for f in found if label_of(f) == REAL]
    false = [f for f in found if label_of(f) != REAL]
    kinds = {k: [f for f in real if kind_of(f["check"]) == k] for k in (CONTRADICT, CHANGED)}
    flagged, with_real, contradict = ({f["accession"] for f in some} for some in (found, real, kinds[CONTRADICT]))
    every, made = dict.fromkeys(sampler.place, 1), {a: compared([r]) for a, r in rows.items()}
    return {"filings": filings or len(sampler.place), "flagged": len(flagged), "contradict_filings": len(contradict), "changed_only_filings": len(with_real - contradict),
            "false_filings": len(flagged - with_real), "filings_with_a_false_flag": len({f["accession"] for f in false}), "flags": len(found),
            "contradict_flags": len(kinds[CONTRADICT]), "changed_flags": len(kinds[CHANGED]), "false_flags": len(false),
            "cant_tell_flags": sum(label_of(f) == CANT_TELL for f in found), "unlabelled": sum(not label_of(f) for f in found), "comparisons": sum(made.values()),
            "by_filing": sampler.share(dict.fromkeys(flagged - with_real, 1), every),
            "by_flag": sampler.share(per_company(false), per_company(found)), "per_1000": sampler.share(per_company(false), made, 1000)}


# --- labels given to flags (phase3/heldout_judge.py writes the sheet) ---
def flag_id(f: dict) -> str:
    """The same comparison of the same two numbers has the same id in every version. If another version compared other numbers, it is judged apart."""
    what = f["accession"], str(f["check"]), f["line"], f["period"], f["printed"], f["difference"]
    return hashlib.sha256("|".join(what).encode()).hexdigest()[:10]


def final_labels(sheet: Path, labels: Path) -> dict[str, dict]:
    """id -> first and final label. If a number wasn't found on a page, the first label is can't tell. The project owner can overrule any label."""
    from .false_alarms import OURS
    found, out = {r["id"]: r["both_found"] == "yes" for r in rows_of(sheet)}, {}
    for r in rows_of(labels):
        first, owner = r["label"].strip().lower(), r["owner_label"].strip().lower()
        if r["id"] not in found or r["id"] in out:
            raise SystemExit(f"STOPPED: {r['id']} is in the labels twice, or isn't in the sheet")
        if bad := {first, owner} - {"", REAL, OURS, CANT_TELL}:
            raise SystemExit(f"STOPPED: unknown label {bad}")
        first = first if found[r["id"]] else CANT_TELL
        out[r["id"]] = {"first": first, "owner": owner, "final": owner or first}
    return out


# --- the report ---
@dataclass
class Section:
    title: str
    header: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    before: list[str] = field(default_factory=list)
    after: list[str] = field(default_factory=list)


def as_plain(title: str, sections: list[Section]) -> str:
    out = [title, WARNING]
    for s in sections:
        out += ["", s.title, *(f"  {x}" for x in s.before)]
        table = [[str(c) for c in row] for row in ([s.header] if s.rows else []) + s.rows]
        wide = [max(len(r[i]) for r in table) for i in range(len(s.header))] if table else []
        out += ["  " + "  ".join(c.ljust(w) for c, w in zip(r, wide)).rstrip() for r in table]
        out += [f"  {x}" for x in s.after]
    return "\n".join(out) + "\n"


def as_markdown(title: str, sections: list[Section]) -> str:
    def cell(c):
        return re.sub(r"([|<>*`\[\]])", r"\\\1", str(c))
    out = [f"## {title}", "", f"> **{WARNING}**"]
    for s in sections:
        out += ["", f"### {s.title}"]
        for x in s.before:
            out += ["", cell(x)]
        if s.rows:
            out += ["", "| " + " | ".join(map(cell, s.header)) + " |", "|" + "---|" * len(s.header),
                    *("| " + " | ".join(map(cell, r)) + " |" for r in s.rows)]
        if s.after:
            out += ["", *(f"- {cell(x)}" for x in s.after)]
    return "\n".join(out) + "\n"


COLUMNS = ["Caught", "Share", "95% range", "Missed", "Of these, wrongly Explained", "Couldn't check", "Flagged in the wrong place", "Nothing planted"]


def catch_row(name: str, errors: list[dict], sampler: Resampler) -> list:
    c, share = counts(errors), rate(errors, sampler)
    explained = f"{c['explained']} ({c['math_only']} by math only)" if c["explained"] else 0
    return [name, f"{c['caught']} of {c['planted']}", "" if share.value is None else percent(share.value), share.range(), c["missed"], explained,
            c["couldnt_check"], c["wrong_place"], c["nothing"]]


RATES = (("all lines", list), ("lines the checks are meant to cover", covered))


def catch_sections(v: Version, sampler: Resampler, note: str = "") -> list[Section]:
    out, errors = [], list(v.errors.values())
    for name, chosen in RATES:
        mine = chosen(errors)
        rows = [catch_row(k, [e for e in mine if e["kind"] == k], sampler) for k in KINDS] + [catch_row("All 7 kinds", seven(mine), sampler)]
        if any(e["kind"] == PRIOR for e in errors):
            rows.append(catch_row("Prior year 5% (check 5), apart", [e for e in mine if e["kind"] == PRIOR], sampler))
        out.append(Section(f"{v.name}: planted errors caught, {name}", ["Kind", *COLUMNS], rows, [note] if note else []))
    return out


def size_section(v: Version, sampler: Resampler) -> Section:
    planted = [e for e in seven(v.errors.values()) if e["result"] != NOTHING]
    rows = [[f"{size}, {name}", *catch_row("", [e for e in chosen(planted) if size_of(e) == size], sampler)[1:-1]]
            for name, chosen in RATES for size in (*dict(SIZES), FROM_ZERO)]
    return Section(f"{v.name}: planted errors by the size of the change", ["Size and lines", *COLUMNS[:-1]], [r for r in rows if r[1] != "0 of 0"],
                   ["The 7 kinds together, by how far the wrong number is from the right one."])


def flagged_row(v: Version, sampler: Resampler) -> list:
    c = Counter(v.filings.values())
    share = sampler.share({a: 1 for a, s in v.filings.items() if s == FLAGGED}, dict.fromkeys(v.filings, 1))
    return [v.name, f"{c[FLAGGED]} of {len(v.filings)}", percent(share.value) if share.bottom else "", share.range(), c[NO_ANSWER], c[NOT_RUN]]


FLAGGED_COLUMNS = ["Version", "Filings flagged", "Share", "95% range", "No answer", "Couldn't run"]


def points(x: float) -> str:
    return f"{100 * x:+.1f}".removesuffix(".0") if x else "0"


def difference_rows(pairs: list[tuple[Version, Version]], sampler: Resampler) -> list[list]:
    """First minus second, only on the errors and filings both have."""
    rows = []
    for one, other in pairs:
        shared = one.errors.keys() & other.errors.keys()
        for name, chosen in RATES:
            def caught(v):
                return per_company(e for e in seven(chosen(v.errors[k] for k in shared)) if e["result"] == CAUGHT)
            planted = [e for e in seven(chosen(one.errors[k] for k in shared)) if e["result"] != NOTHING]
            d = sampler.difference(caught(one), caught(other), per_company(planted))
            rows.append([f"{one.name} minus {other.name}", f"errors caught, {name}", d.bottom, points(d.value) if d.bottom else "", d.range(points)])
        both = one.filings.keys() & other.filings.keys()
        d = sampler.difference(*({a: 1 for a in both if v.filings[a] == FLAGGED} for v in (one, other)), dict.fromkeys(both, 1))
        rows.append([f"{one.name} minus {other.name}", "unchanged filings flagged", d.bottom, points(d.value) if d.bottom else "", d.range(points)])
    return rows


def check_section(run: Run) -> Section:
    names = ("Pass", "Explained", "Explained: Math only, no note found", "Needs review", "Couldn't check")
    rows = []
    for v in CHECKS:
        read_ = [r for r in run.checks[v].values() if "error" not in r]
        for n in range(1, 6):
            c = Counter(next(x["label"] for x in r["results"] if x["check"] == n) for r in read_)
            rows.append([v, n, *(c[k] for k in names), len(run.companies) - len(read_)])
    return Section("Unchanged filings by check", ["Version", "Check", *names, "Filing couldn't be read"], rows)


def corrected_section(run: Run, dqc: dict[str, bool | None]) -> list[Section]:
    """Real errors, never added to planted ones. Only "real correction, within what the checks test" counts toward a catch rate."""
    def checks(v, c):
        return [x["check"] for x in run.corrected_checks[v].get(c["accession"], {}).get("results", []) if x["label"] == "Needs review"]
    early = [c for c in run.corrected if c["changed_only_before_notice"] == "yes"]
    rest = [c for c in run.corrected if c not in early]
    groups = sorted({(c["label"], c["group"]) for c in rest})
    parts = [(f"{a}, {b} what the checks test" if b in ("within", "outside", "within what the checks test") else ", ".join(filter(None, (a, b))),
              [c for c in rest if (c["label"], c["group"]) == (a, b)]) for a, b in groups]
    parts.append(("changed only before the notice, any label", early))
    rows, detail, notes = [], [], []
    for name, mine in parts:
        rows.append([name, len(mine), *(sum(bool(checks(v, c)) for c in mine) for v in CHECKS), sum(bool(dqc.get(c["accession"])) for c in mine),
                     sum(bool(dqc.get(c["accession"]) or checks(MAIN, c)) for c in mine), sum("error" in run.corrected_checks[MAIN].get(c["accession"], {"error": ""}) for c in mine),
                     sum(dqc.get(c["accession"]) is None for c in mine)])
        for c in mine:
            if found := checks(MAIN, c):
                detail.append([c["company"], name, " and ".join(map(str, found)), c["why"]])
    tested = [c for c in rest if c["label"] == "real correction" and c["group"].startswith("within")]
    if tested:
        for v in CHECKS:
            k = sum(any(n < 5 for n in checks(v, c)) for c in tested)
            low, high = exact(k, len(tested))
            notes.append(f"{v} caught {k} of the {len(tested)} real corrections within what the checks test ({percent(k / len(tested))}, exact 95% range {percent(low)} to {percent(high)}).")
        notes.append("Read each of these flags against the reason in the next table: a flag about something else isn't a catch.")
    elif any(c["group"] == NOT_GROUPED for c in rest):
        notes.append("The real corrections haven't been put in groups yet (within or outside what the checks test), so there is no catch rate on real errors.")
    else:
        notes.append("No real correction is within what the checks test, so there is no catch rate on real errors.")
    notes += ["A flag from check 5 compares with last year's filing. It isn't a catch of the original error.",
              "A flag on an \"outside\" filing isn't a catch either."]
    return [Section("Real corrected filings (never added to planted errors)", ["Group", "Filings", *(f"{v} flagged" for v in CHECKS), "DQC number rules flagged",
                    "Combined flagged", "Checks couldn't read", "DQC couldn't run"], rows, after=notes),
            Section(f"Corrected filings flagged by {MAIN}", ["Company", "Group", "Checks", "Why it is in this group"], detail)]


def count_section(run: Run, main: Version, by: str, label_of) -> Section:
    rows = []
    for name in sorted({c[by] for c in run.companies.values()}):
        mine = {a for a, c in run.companies.items() if c[by] == name}
        c, p = (counts([e for e in chosen if e["accession"] in mine]) for chosen in
                (seven(main.errors.values()), [e for e in main.errors.values() if e["kind"] == PRIOR]))
        row = [name, len(mine), sum(main.filings[a] == FLAGGED for a in mine)]
        if label_of:
            found = [f for f in flag_list(run.checks[MAIN]) if f["accession"] in mine]
            row += [len({f["accession"] for f in found} - {f["accession"] for f in found if label_of(f) == REAL}),
                    f"{sum(label_of(f) != REAL for f in found)} of {len(found)}"]
        rows.append([*row, f"{c['caught']} of {c['planted']}", c["couldnt_check"], f"{p['caught']} of {p['planted']}"])
    return Section(f"{MAIN} by {by}, counts only", [by.capitalize(), "Filings", "Flagged", *(["False alarms by filing", "Wrong individual flags"] if label_of else []),
                                                    "Planted errors caught", "Couldn't check", "Prior year 5% caught"], rows)


def four_way(versions: list[Version], groups: dict[str, tuple]) -> list[Section]:
    """Only the filings and errors that my checks, DQC and the AI all ran."""
    mine, dqc, dqc_all, ai, both, both_all = versions
    filings = {a for a in ai.filings if all(v.filings.get(a, NOT_RUN) != NOT_RUN for v in (mine, dqc, ai))}
    errors = {k for k in ai.errors if k[0] in filings and k in mine.errors and k in dqc.errors and dqc.errors[k]["ran"] and ai.errors[k]["ran"]}
    title = "Four-way comparison"
    if not filings:
        return [Section(title, before=["No filing has been run by all four versions yet."])]
    sampler, small = Resampler({a: groups[a] for a in filings}), [only(v, filings, errors) for v in versions]
    note = [f"{len(filings)} filings and {len(errors)} planted errors that all four versions ran. Out of the AI's {len(ai.filings)} filings and {len(ai.errors)} errors."]
    if sampler.alone:
        note.append(f"{sampler.alone} of these companies are the only one from their group, so those were resampled together, not within groups.")
    out = [Section(f"{title}: unchanged filings flagged, before any judging", FLAGGED_COLUMNS, [flagged_row(v, sampler) for v in small], [WARNING, *note],
                   ["Only my checks' flags are judged one by one, so this comparison uses the count before judging for every version."])]
    if not errors:
        return out
    judged_apart = [v for v in small if v.name not in (DQC_ALL, COMBINED_ALL)]  # copies ran only the number rules
    for name, chosen in RATES:
        out.append(Section(f"{title}: planted errors caught, {name}", ["Version", *COLUMNS], [catch_row(v.name, seven(chosen(v.errors.values())), sampler) for v in judged_apart],
                           [WARNING], ["The all-lines rate is the fair one between versions, because the covered lines are the ones my checks cover."] if chosen is covered else []))
    kinds = [[k, *(f"{c['caught']} of {c['planted']}" for v in judged_apart for c in [counts([e for e in v.errors.values() if e["kind"] == k])])] for k in KINDS]
    out.append(Section(f"{title}: errors caught by kind, all lines, counts only", ["Kind", *(v.name for v in judged_apart)], kinds))
    m, d, _, a, b, _ = small
    out.append(Section(f"{title}: differences, in percentage points", ["Versions", "Measure", "Out of", "Difference", "95% range"],
                       difference_rows([(m, d), (m, a), (d, a), (b, m), (b, d)], sampler)))
    return out


def report(run: Run, label_of=None, report_of=None, first_labels: str = "") -> list[Section]:
    groups = {a: c["group"] for a, c in run.companies.items()}
    sampler, mine = Resampler(groups), {v: by_checks(run, v) for v in CHECKS}
    if report_of is None:
        from .tune import filing

        @cache
        def report_of(a):
            return load(run.edgar, filing(run.edgar, run.filings[a]["10-K"]))
    dqc, dqc_all, other = by_dqc(run, report_of)
    main, ai = mine[MAIN], by_ai(run)
    both, both_all = combine(COMBINED, main, dqc), combine(COMBINED_ALL, main, dqc_all)
    note = [WARNING]
    if sampler.alone:
        note.append(f"{sampler.alone} companies are the only one from their group, so they were resampled together.")
    out = [Section("Unchanged filings flagged, before any judging", FLAGGED_COLUMNS, [flagged_row(v, sampler) for v in (*mine.values(), dqc_all, dqc, both_all, both)]
                   + ([flagged_row(ai, Resampler({a: groups[a] for a in ai.filings}))] if ai.filings else []), note,
                   ["Flagged means at least one Needs review, a DQC finding, or a line named by the AI. A filing that couldn't run stays in the total."])]
    rows = []
    for v in CHECKS:
        found, made = flag_list(run.checks[v]), {a: compared([r]) for a, r in run.checks[v].items()}
        share = sampler.share(per_company(found), made, 1000)
        rows.append([v, len(found), sum(kind_of(f["check"]) == CONTRADICT for f in found), sum(kind_of(f["check"]) == CHANGED for f in found), sum(made.values()),
                     f"{share.value:.1f}", share.range("{:.1f}".format)])
    out.append(Section("Individual flags, before any judging", ["Version", "Flags", "Checks 1 to 4", "Check 5", "Comparisons made", "Per 1,000", "95% range"], rows))
    out.append(check_section(run))
    if label_of:
        out += judged_sections(run, label_of, sampler, first_labels)
    else:
        out.append(Section("False alarms after judging", before=["The flags haven't been judged yet."]))
    out += catch_sections(main, sampler, WARNING) + [size_section(main, sampler)]
    for name, chosen in RATES:
        out.append(Section(f"The three versions of my checks: planted errors caught, {name}", ["Version", *COLUMNS],
                           [catch_row(label + v, some(chosen(mine[v].errors.values())), sampler) for v in CHECKS
                            for label, some in (("", seven), ("prior year 5%, ", lambda errors: [e for e in errors if e["kind"] == PRIOR]))]))
    out.append(Section("Differences between versions, in percentage points", ["Versions", "Measure", "Out of", "Difference", "95% range"],
                       difference_rows([(main, mine["checks-v2"]), (main, mine["checks-v1"]), *([(main, dqc), (both, main)] if dqc.errors else [])], sampler)))
    if dqc.errors:
        out += catch_sections(dqc, sampler, "The copies with a planted error ran only the number-comparing rules.") + catch_sections(both, sampler)
        out[-1].after.append(f"DQC, counted the way phase3.dqc_score does: {other.get('caught by phase3.dqc_score', 0)} caught. {other.get('only there', 0)} of them only repeat "
                             f"a finding the unchanged filing already has, and {other.get('only here', 0)} more count here because the message uses the line's full name in place of its tag.")
        out[-1].after.append("DQC's score carries some luck that the ranges don't show. Its rule 0118 finds different things depending on Python's internal ordering and the folder's "
                             "name. On 54 tuning copies two equally fair ways of running it caught 39 and 35. This run used one fixed way.")
    if ai.errors:
        out += catch_sections(ai, Resampler({a: groups[a] for a in ai.filings}))
    out += four_way([main, dqc, dqc_all, ai, both, both_all], groups)
    seen = {a: bool(dqc_score.numbers_only(r["findings"])) if "findings" in r else None for a, r in run.dqc_corrected.items()}
    return out + corrected_section(run, seen) + [count_section(run, main, by, label_of) for by in ("industry", "size")]


def judged_sections(run: Run, label_of, sampler: Resampler, first_labels: str) -> list[Section]:
    s = {v: after_judging(run.checks[v], label_of, sampler) for v in CHECKS}

    def line(name, show):
        return [name, *(show(s[v]) for v in CHECKS)]

    def by_filing(x):
        return f"{x['false_filings']} of {x['filings']} ({percent(x['by_filing'].value)})"

    def by_flag(x):
        return f"{x['false_flags']} of {x['flags']} ({percent(x['by_flag'].value)})" if x["flags"] else "0 of 0"
    rows = [line("Flagged filings", lambda x: f"{x['flagged']} of {x['filings']}"),
            line("Individual flags", lambda x: x["flags"]),
            line("False alarms by filing", by_filing), line("Wrong individual flags", by_flag),
            line("  95% range, by filing", lambda x: x["by_filing"].range()), line("  95% range, individual flags", lambda x: x["by_flag"].range()),
            line("Filings with numbers that contradict each other", lambda x: x["contradict_filings"]),
            line("Filings with only changed numbers and no note found", lambda x: x["changed_only_filings"]),
            line("Filings with at least one wrong flag", lambda x: x["filings_with_a_false_flag"]),
            line("Real flags: contradict each other", lambda x: x["contradict_flags"]),
            line("Real flags: changed with no note found", lambda x: x["changed_flags"]),
            line("Wrong flags: can't tell", lambda x: x["cant_tell_flags"]), line("Wrong flags: without a label", lambda x: x["unlabelled"]),
            line("Wrong flags per 1,000 comparisons", lambda x: f"{x['per_1000'].value:.1f}"),
            line("  95% range", lambda x: x["per_1000"].range("{:.1f}".format))]
    return [Section("False alarms after judging", ["", *CHECKS], rows, [WARNING],
                    ["Numbers that contradict each other are the stronger evidence. A changed number with no note found may have a good reason that isn't stated.",
                     *([first_labels] if first_labels else [])])]


def write(run: Run, sections: list[Section], where: Path) -> None:
    title = f"Phase 3 results: {run.title}"
    where.with_suffix(".txt").write_text(as_plain(title, sections), encoding="utf-8")
    where.with_suffix(".md").write_text(as_markdown(title, sections), encoding="utf-8")
    print(as_plain(title, sections))


def main(words: list[str]) -> int:
    if len(words) == 2 and words[0] == "tuning":
        labels = judged()
        run = tuning()
        write(run, report(run, lambda f: labels.get(key(f), "")), Path(words[1]) / "heldout-rehearsal")
        return 0
    if words:
        raise SystemExit("Use: python -m phase3.heldout_score [tuning FOLDER]")
    from . import heldout, heldout_files, heldout_judge
    whole = sealed(heldout.OUT, HERE / heldout.FINGERPRINT)
    same_checks()
    heldout.same_since_start()
    run = held_out(heldout.OUT, heldout.companies("held-out"), heldout_files.HeldOutOnly())
    label_of, note = None, ""
    if heldout_judge.LABELS.exists():
        labels = final_labels(heldout_judge.SHEET, heldout_judge.LABELS)
        changed = [k for k, v in labels.items() if v["owner"] and v["owner"] != v["first"]]
        note = heldout_judge.agreement(rows_of(heldout_judge.LABELS)) + f" The project owner changed {len(changed)} of {len(labels)} labels. All labels are in {heldout_judge.LABELS.name}."
        if not labels or any(v["owner"] or v["first"] != CANT_TELL and v["first"] for v in labels.values()):  # code fills in some can't tells by itself
            def label_of(f):
                return labels.get(flag_id(f), {"final": ""})["final"]
    sections = report(run, label_of, first_labels=note)
    sealed(heldout.OUT, HERE / heldout.FINGERPRINT)  # counting changed nothing
    sections[0].before.append(f"Fingerprint of the results: {whole}")
    write(run, sections, HERE / "heldout-results")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
