"""Counts the fair test by the rules in FAIRTEST.md and writes fair-results.md: python -m phase3.fair_score [practice]

It refuses to count before the project owner has judged the 10 flags, or has said in writing to go on without that.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter

from . import fair, fair_judge, heldout
from .fair_judge import UNRELIABLE_FROM
from .false_alarms import CONTRADICT, REAL, kind_of
from .heldout_judge import agreement
from .heldout_score import Resampler, Section, after_judging, as_markdown, as_plain, flag_id, flag_list, per_company, percent, points, rows_of
from .plant import CANT, CAUGHT, NOTHING, PRIOR

ALL = next(iter(fair.GROUPS))
OLD, MAIN = fair.OLD, fair.MAIN
SHOWN = (MAIN, OLD)
ALLOWED = 0.01  # checks-v4 may catch at most 1 percentage point fewer planted errors
LIMITS = ["No small insurers: the 5 places for them went to large companies, so this says nothing about small insurers. Only 1 of the 5 mid-size utilities is really mid-size.",
          "Two funds are included, Grayscale Litecoin Trust and Teucrium Commodity Trust. They aren't ordinary companies.",
          "EchoStar has the same controlling owner as CONX, a company used while making the checks. Every table is also shown without it.",
          "Only companies listed today and only 10-Ks filed in 2024. \"No known corrections\" doesn't prove a filing is right.",
          "Claude wrote the checks and also judged the flags, and both rounds were done by the same AI model.",
          "Planted errors change one number. Real mistakes often change several that still agree with each other."]


def only(row: dict, numbers: tuple[int, ...]) -> dict:
    return row | {"results": [x for x in row["results"] if x["check"] in numbers]} if "error" not in row else row


def errors(rows: dict[str, dict], drawn: dict[str, dict], group: str) -> dict[str, list[dict]]:
    """The planted errors by where they are, with this group's result. If a filing couldn't be read, its errors stay in the total as Couldn't check."""
    out = {"this year": [], "last year, one per filing": [], "last year, extra": []}
    for a, plan in drawn.items():
        done = {(k, x["fact_id"], x["kind"]): x["outcomes"][group] for k in ("plants", "extra") for x in rows[a].get(k, [])}
        for kind in ("plants", "extra"):
            for x in plan[kind]:
                got = done.get((kind, x["fact_id"], x["kind"]), {"result": CANT if x["now"] else NOTHING, "wrongly_explained": ""})
                where = "last year, extra" if kind == "extra" else "last year, one per filing" if x["kind"] == PRIOR else "this year"
                covered = any(int(c) in fair.GROUPS[group] for c in x["covered_by"].split())
                if got["result"] != NOTHING:
                    out[where].append(got | {"accession": a, "covered": covered})
    return out


def caught(found: list[dict]) -> dict[str, int]:
    return per_company(e for e in found if e["result"] == CAUGHT)


def false_filings(rows: dict[str, dict], label_of) -> dict[str, int]:
    """Flagged filings with no real flag."""
    found = flag_list(rows)
    return dict.fromkeys({f["accession"] for f in found} - {f["accession"] for f in found if label_of(f) == REAL}, 1)


def cell(share) -> str:
    return f"{share.top:g} of {share.bottom} ({percent(share.value)}), {share.range()}" if share.bottom else "0 of 0"


def table(group: str, rows: dict, drawn: dict, label_of, sampler: Resampler, mark: str, check: str) -> Section:
    numbers = fair.GROUPS[group]
    mine = {v: {a: only(r, numbers) for a, r in rows[v].items()} for v in SHOWN}
    s = {v: after_judging(mine[v], label_of, sampler) for v in SHOWN}
    e = {v: errors(rows[v], drawn, group) for v in SHOWN}

    def line(name, show):
        return [name, *(show(v) for v in SHOWN)]

    def rate(found):
        return cell(sampler.share(caught(found), per_company(found)))
    every = {v: [x for part in e[v].values() for x in part] for v in SHOWN}
    out = [line("Filings flagged", lambda v: f"{s[v]['flagged']} of {s[v]['filings']}"),
           line(f"False alarms by filing{mark}", lambda v: cell(s[v]["by_filing"])),
           line(f"Wrong individual flags{mark}", lambda v: cell(s[v]["by_flag"])),
           line("Owner's own check of the labels", lambda v: check)]
    if any(kind_of(n) == CONTRADICT for n in numbers):
        out.append(line("Real flags: numbers contradict each other", lambda v: s[v]["contradict_flags"]))
    if 5 in numbers:
        out.append(line("Real flags: changed with no note found", lambda v: s[v]["changed_flags"]))
    out += [line("Wrong flags: can't tell or no label", lambda v: s[v]["cant_tell_flags"] + s[v]["unlabelled"]),
            line("Errors planted in this year's numbers caught, all lines", lambda v: rate(e[v]["this year"]))]
    if any(x["covered"] for x in e[MAIN]["this year"]):
        out.append(line("  only lines these checks are meant to cover", lambda v: rate([x for x in e[v]["this year"] if x["covered"]])))
    out += [line("Errors planted in last year's numbers caught, one per filing", lambda v: rate(e[v]["last year, one per filing"])),
            line("Errors planted in last year's numbers caught, extra ones", lambda v: rate(e[v]["last year, extra"])),
            line("Planted errors wrongly explained", lambda v: sum(bool(x["wrongly_explained"]) for x in every[v])),
            line("Planted errors that couldn't be checked", lambda v: sum(x["result"] == CANT for x in every[v])),
            line("Planted errors that crashed the checks (counted as missed)", lambda v: sum("crashed" in x for x in every[v])),
            line("Filings that couldn't be read", lambda v: sum("error" in r for r in rows[v].values()))]
    notes = ["The rules count only check 5 as meant to find errors in last year's numbers. Checks 1 to 4 also find many, because they add up that column too."] if group == "checks 1 to 4" else []
    return Section(group[0].upper() + group[1:], ["", *SHOWN], out, after=notes)


def differences(group: str, rows: dict, drawn: dict, label_of, sampler: Resampler) -> dict:
    """checks-v4 minus checks-v3 on the same companies."""
    numbers, every = fair.GROUPS[group], dict.fromkeys(sampler.place, 1)
    false = {v: false_filings({a: only(r, numbers) for a, r in rows[v].items()}, label_of) for v in SHOWN}
    e = {v: errors(rows[v], drawn, group) for v in SHOWN}
    e = {v: {"this year": x["this year"], "last year": x["last year, one per filing"] + x["last year, extra"]} for v, x in e.items()}
    return {"false alarms by filing": sampler.difference(false[MAIN], false[OLD], every)} | {
        f"errors planted in {k}'s numbers caught": sampler.difference(caught(e[MAIN][k]), caught(e[OLD][k]), per_company(e[MAIN][k])) for k in ("this year", "last year")}


def verdict(d: dict, unreliable: bool) -> list[str]:
    """The three conditions for "better", fixed before any filing was downloaded. They are decided on all five checks together."""
    false = d["false alarms by filing"]
    parts = [("v4's false alarms by filing are lower than v3's", false.top < 0),
             ("the 95% range of that difference doesn't include zero", false.low is not None and (false.high < 0 or false.low > 0)),
             ("v4 catches at most 1 percentage point fewer planted errors, in this year's and in last year's numbers",
              all(x.value is None or x.value >= -ALLOWED for k, x in d.items() if k.startswith("errors")))]
    out = [f"{'Yes' if ok else 'No'}: {what}." for what, ok in parts]
    if unreliable:
        return [*out, "NOT DECIDED: the false alarm numbers are unreliable until every flag is judged again."]
    return [*out, "checks-v4 was shown to be better than checks-v3." if all(ok for _, ok in parts) else "checks-v4 was NOT shown to be better than checks-v3."]


def owners_check(p: fair.Place) -> tuple[dict[str, str], str, int]:
    """The owner's labels, how the check is described next to every score, and the number of disagreements."""
    if p.file("owner.csv").exists():
        fair_judge.committed(p, "owner.csv")
        rows = rows_of(p.file("owner.csv"))
        n = sum(r["disagreed"] == "yes" for r in rows)
        return {r["id"]: r["owner_label"] for r in rows}, f"disagreed on {n} of {len(rows)}", n
    if p.file("owner-skipped.json").exists():
        fair_judge.committed(p, "owner-skipped.json")
        return {}, "not done, the owner chose to go on without it", 0
    raise SystemExit("REFUSED: the project owner hasn't judged the 10 flags yet, so no score is counted")


def by(what: str, rows: dict, companies: dict[str, dict], label_of) -> Section:
    out = []
    for name in sorted({c[what] for c in companies.values()}):
        line = [name, sum(c[what] == name for c in companies.values())]
        for v in SHOWN:
            mine = {a: r for a, r in rows[v].items() if companies[a][what] == name}
            found = flag_list(mine)
            line += [len(false_filings(mine, label_of)), f"{sum(label_of(f) != REAL for f in found)} of {len(found)}"]
        out.append(line)
    return Section(f"By {what}, all five checks, counts only", [what.capitalize(), "Filings", *(f"{v}: {x}" for v in SHOWN for x in ("false alarms by filing", "wrong individual flags"))], out)


def report(p: fair.Place) -> list[Section]:
    seal = fair_judge.ready(p)
    fair_judge.committed(p, "flags.csv", "flag-labels.csv", "check-10.md")
    owner, check, apart = owners_check(p)
    first = rows_of(p.file("flag-labels.csv"))
    sets = [("", {r["id"]: r["label"] for r in first})]
    if p.file("flag-labels-again.csv").exists():
        fair_judge.committed(p, "flag-labels-again.csv")
        sets = [("Judged again: ", {r["id"]: r["label"] for r in rows_of(p.file("flag-labels-again.csv"))}), ("First judging, unreliable: ", sets[0][1])]
    with open(p.list, encoding="utf-8") as f:
        companies = {r["accession"]: {"company": r["company"], "industry": r["industry"], "size": r["size"], "group": (r["industry"], r["filled_group"])} for r in csv.DictReader(f)}
    rows = fair_judge.rows(p)
    companies = {a: companies[a] for a in rows[MAIN]}
    drawn = {a: heldout.read(p.out / "plants" / f"{a}.json") for a in companies}
    sampler = Resampler({a: c["group"] for a, c in companies.items()})
    out = [Section("What this is", before=[
        f"{len(companies)} filings with no known corrections, checked by {MAIN} (main version) and {OLD}. Each share has its 95% range by company.",
        agreement(first), f"The project owner's own check of the labels: {check}.",
        *([f"UNRELIABLE: the owner disagreed on {apart}, so the false alarm numbers can't be relied on until every flag is judged again with a written reason and a quote."]
          if apart >= UNRELIABLE_FROM and len(sets) == 1 else []), f"Fingerprint of the results: {seal}"])]
    for title, labels in sets:
        unreliable = apart >= UNRELIABLE_FROM and title != "Judged again: "

        def label_of(f, labels=labels):
            return owner.get(flag_id(f)) or labels.get(flag_id(f), "")
        found = {g: differences(g, rows, drawn, label_of, sampler) for g in fair.GROUPS}
        out.append(Section(f"{title}Is checks-v4 better?", before=verdict(found[ALL], unreliable)))
        for g in fair.GROUPS:
            s = table(g, rows, drawn, label_of, sampler, " (UNRELIABLE)" if unreliable else "", check)
            s.title = f"{title}{s.title}"
            out.append(s)
        out.append(Section(f"{title}checks-v4 minus checks-v3, in percentage points", ["Checks", "Measure", "Out of", "Difference", "95% range"],
                           [[g, k, d.bottom, points(d.value) if d.bottom else "", d.range(points)] for g in fair.GROUPS for k, d in found[g].items()]))
        rest = {a for a, c in companies.items() if not c["company"].startswith("EchoStar")}
        if len(rest) < len(companies):
            fewer = Resampler({a: companies[a]["group"] for a in rest})
            some, plan = {v: {a: r for a, r in rows[v].items() if a in rest} for v in rows}, {a: d for a, d in drawn.items() if a in rest}
            for g in fair.GROUPS:
                s = table(g, some, plan, label_of, fewer, " (UNRELIABLE)" if unreliable else "", check)
                s.title = f"{title}{s.title}, without EchoStar"
                out.append(s)
            d = differences(ALL, some, plan, label_of, fewer)["false alarms by filing"]
            out[-1].after.append(f"Without EchoStar, v4's false alarms by filing minus v3's, all five checks: {points(d.value)} percentage points ({d.range(points)}).")
        out += [by(what, rows, companies, label_of) for what in ("size", "industry")]
        for s in out[-2:]:
            s.title = title + s.title
            s.after = [f"The owner's own check of the labels: {check}." + (" These false alarm numbers are UNRELIABLE." if unreliable else "")]
    lost = Counter((c["company"], rows[v][a]["error"]) for v in SHOWN for a, c in companies.items() if "error" in rows[v][a])
    out.append(Section("Filings that couldn't be read", ["Company", "Why", "Versions"], [[*k, n] for k, n in sorted(lost.items())], before=[] if lost else ["None."]))
    out.append(Section("Limits", before=LIMITS if p.real else ["This is a rehearsal on filings that were studied while making checks-v4. Its numbers are practice scores."]))
    return out


def main(words: list[str]) -> int:
    csv.field_size_limit(10**9)
    p, words = fair.place(words)
    if words:
        raise SystemExit(__doc__)
    sections = report(p)
    title = "Fair test of checks-v4" if p.real else "REHEARSAL, not a score: the fair test's program on old filings"
    p.file("results.md").write_text(as_markdown(title, sections), encoding="utf-8")
    p.file("results.txt").write_text(text := as_plain(title, sections), encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
