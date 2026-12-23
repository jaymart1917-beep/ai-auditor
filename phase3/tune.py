"""Runs the checks on the TUNING set only and saves the results under the checks' version.

    python -m phase3.tune checks-v1

Held-out filings are never listed, opened or tested here: any request for a file of a filing outside the tuning set stops the run.
"""
from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace

from auditor.checks import Auditor
from auditor.edgar import DATA, ROOT, Edgar, Filing
from auditor.statements import load

from . import plant
from .choose import HERE
from .filings import MANIFEST

OUT = DATA / "phase3" / "tuning"
PLANTS = HERE / "plants-tuning.csv"


def tuning() -> list[dict]:
    """One entry per tuning company: its filings by role. Nothing about held-out companies leaves this function."""
    companies: dict[tuple, dict] = {}
    for x in json.loads(MANIFEST.read_text(encoding="utf-8")):
        if x["set"] not in ("tuning", "tuning, corrected"):
            continue
        entry = companies.setdefault((x["set"], x["company"]), {"set": x["set"], "company": x["company"]})
        entry[x["role"]] = x
    return list(companies.values())


class TuningOnly(Edgar):
    """The saved files, with every filing outside the tuning set locked."""

    def __init__(self):
        super().__init__(offline=True)
        self.allowed = {x["accession"].replace("-", "") for c in tuning() for x in c.values() if isinstance(x, dict) and "accession" in x}

    def get(self, url, max_age=None):
        found = re.search(r"/Archives/edgar/data/\d+/(\d{18})/", url)
        if found and found[1] not in self.allowed:
            raise SystemExit(f"STOPPED: this filing isn't in the tuning set: {url}")
        return super().get(url, max_age)


def filing(edgar: Edgar, x: dict) -> Filing:
    """The main document's name isn't in the manifest, but a filing's own summary names its tagged pages."""
    f = Filing(x["company"], x["company"], x["cik"], x["accession"], x["form"], x["filed"], x["period"], "")
    names = edgar.filing_files(f)
    instance = next((n for n in names if n.endswith("_htm.xml")), "")
    return replace(f, primary_doc=instance.removesuffix("_htm.xml") + ".htm" if instance else "")


def results_of(results) -> list[dict]:
    return [{"check": r.number, "label": r.shown, "summary": r.summary, "tests": [
        {"name": t.name, "label": t.shown, "note": t.note, "period": str(t.period.end) if t.period else "",
         "printed": str(t.printed.fact.value) if t.printed else "", "difference": "" if t.difference is None else str(t.difference),
         "parts": [[p.label, str(p.weight * p.fact.value)] for p in t.parts]}
        for t in r.tests if t.label != "Pass"]} for r in results]


def one(job: tuple[dict, bool]) -> dict:
    """Everything about one company: its own results, then its planted errors."""
    company, draw_plants = job
    edgar, out = TuningOnly(), {"set": company["set"], "company": company["company"]}
    try:
        report = load(edgar, filing(edgar, company["10-K"]))
        prior = company.get("year before", {})
        last_year = load(edgar, filing(edgar, prior)) if prior.get("accession") and not prior["problem"] else None
        before = Auditor(report, last_year).run()
    except Exception as e:  # reported as a filing that couldn't be read, never skipped silently
        return out | {"error": f"{type(e).__name__}: {e}"}
    out |= {"link": report.filing.doc_url, "accession": report.filing.accession, "statements": [s.kind for s in report.statements],
            "results": results_of(before)}
    if company["set"] != "tuning":
        return out
    plants = plant.draw(report, last_year, "filing") if draw_plants else saved_plants(report.filing.accession)
    out["plants"] = [asdict(p) | plant.test(report, last_year, before, p) for p in plants]
    return out


def saved_plants(accession: str) -> list[plant.Plant]:
    with open(PLANTS, encoding="utf-8") as f:
        return [plant.Plant(**r) for r in csv.DictReader(f) if r["accession"] == accession]


def version() -> str:
    """The commit of the checks that ran, marked if they have changes that aren't committed."""
    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    return git("log", "-1", "--format=%h", "--", "auditor") + ("+changes" if git("status", "--short", "--", "auditor") else "")


def score(rows: list[dict]) -> list[str]:
    main = [r for r in rows if r["set"] == "tuning"]
    lines = [f"{len(main)} filings with no known corrections, {sum('error' in r for r in main)} couldn't be read"]
    read = [r for r in main if "error" not in r]
    for n in range(1, 6):
        lines.append(f"  check {n}: " + ", ".join(f"{v} {k}" for k, v in Counter(
            next(x["label"] for x in r["results"] if x["check"] == n) for r in read).most_common()))
    flagged = [r["company"] for r in read if any(x["label"] == "Needs review" for x in r["results"])]
    lines.append(f"  flagged: {len(flagged)} of {len(main)}")
    plants = [p for r in read for p in r["plants"]]
    for title, chosen in (("all lines", plants), ("lines the checks are meant to cover", [p for p in plants if p["covered_by"]])):
        lines.append(f"planted errors, {title}")
        for kind in (*plant.KINDS, "all 7 kinds", plant.PRIOR):
            mine = [p for p in chosen if (p["kind"] != plant.PRIOR if kind == "all 7 kinds" else p["kind"] == kind)]
            c = Counter(p["result"] for p in mine)
            real = len(mine) - c[plant.NOTHING]
            lines.append(f"  {kind:15} caught {c['Caught']:3} of {real:3} ({c['Caught'] / max(real, 1):4.0%}), missed {c['Missed']:3}, "
                         f"couldn't check {c[plant.CANT]:3} | explained wrongly {sum(bool(p['wrongly_explained']) for p in mine):2}, "
                         f"wrong place {sum(bool(p['wrong_place']) for p in mine):2}, nothing planted {c[plant.NOTHING]}")
    return lines + corrected(rows)


def corrected(rows: list[dict]) -> list[str]:
    """Corrected filings, in groups fixed before any check ran: phase3/labels.csv and phase3/groups-tuning.csv."""
    with open(HERE / "groups-tuning.csv", encoding="utf-8") as f:
        groups = {g["company"]: g for g in csv.DictReader(f)}
    mine = [(groups[r["company"]], r) for r in rows if r["set"] != "tuning"]
    lines = [f"corrected filings: {len(mine)}"]
    early = [(g, r) for g, r in mine if g["changed_only_before_notice"] == "yes"]
    rest = [(g, r) for g, r in mine if g["changed_only_before_notice"] != "yes"]
    parts = [(f"{label}{' (' + group + ' what the checks test)' if group else ''}",
              [r for g, r in rest if (g["label"], g["group"]) == (label, group)])
             for label, group in sorted({(g["label"], g["group"]) for g, _ in rest})]
    for name, found in [*parts, ("changed only before the notice, any label", [r for _, r in early])]:
        for r in found:
            flags = [str(x["check"]) for x in r.get("results", []) if x["label"] == "Needs review"]
            r["flags"] = f"check {' and '.join(flags)}" if flags else ""
        lines.append(f"  {name}: {sum(bool(r['flags']) for r in found)} of {len(found)} flagged"
                     + "".join(f"\n      {r['company']}: {r['flags']}" for r in found if r["flags"]))
    return lines


def main() -> int:
    name, started = sys.argv[1], time.time()
    draw_plants = not PLANTS.exists()
    if (OUT / f"{name}.json").exists() and name.startswith("checks-v"):
        raise SystemExit(f"{name} already has saved results. They are kept as they are.")
    with ProcessPoolExecutor(4) as pool:  # memory is shared with the AI model
        rows = list(pool.map(one, [(c, draw_plants) for c in tuning()]))
    if draw_plants:
        with open(PLANTS, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(plant.Plant.__dataclass_fields__))
            w.writeheader()
            w.writerows({k: p[k] for k in plant.Plant.__dataclass_fields__} for r in rows for p in r.get("plants", []))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps({"checks": version(), "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    text = "\n".join([f"{name}, checks at commit {version()}", *score(rows)])
    (HERE / f"tuning-{name}.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"{time.time() - started:.0f} seconds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
