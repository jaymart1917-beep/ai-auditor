"""Judging the fair test's flags, by FAIRTEST.md and phase3/judge-brief.md. Add the word practice to use the rehearsal's files.

    python -m phase3.fair_judge sheet                       every flag of both versions once, with its quotes. Not which version raised it
    python -m phase3.fair_judge packets ROUND PARTS FOLDER  the flags handed out to the judges. ROUND is 1, 2 or again
    python -m phase3.fair_judge find PATTERN COMPANY        for the judges: every sentence or row of both filings with these words
    python -m phase3.fair_judge collect ROUND FOLDER        the judges' answers, checked and saved
    python -m phase3.fair_judge combine                     labels of rounds 1 and 2 that disagree become "can't tell"
    python -m phase3.fair_judge ten                         10 random flags for the project owner, without the judges' labels
    python -m phase3.fair_judge owner "1 = LABEL: why" ...  the owner's labels, all at once. Or: owner skip "their words"

Each step needs the one before it to be committed, and no label file is ever overwritten. No score is counted here.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from auditor.passages import squash
from auditor.statements import load

from . import fair, heldout, heldout_judge as old, heldout_score, judge_packets
from .false_alarms import CANT_TELL, OURS, REAL
from .heldout_judge import NOT_FOUND, ROUND_COLUMNS, Pages, shuffled
from .heldout_score import flag_id, flag_list, rows_of

UNRELIABLE_FROM = 2  # disagreements on the owner's flags
OWNER_COLUMNS = ["number", "id", "company", "line", "period", "owner_label", "owner_reason", "judges_label", "judges_reason", "disagreed"]
AGAIN_COLUMNS = [*ROUND_COLUMNS, "quote"]
NOTE_COLUMNS = ["company", "filing", "words", "flags", "matches", "quote", "link"]


def save(path: Path, columns: list[str], table: list[dict]) -> None:
    """All or nothing. Half a file would look finished, and could never be replaced."""
    part = path.with_suffix(".tmp")
    old.save(part, columns, table)
    os.replace(part, path)


def committed(p: fair.Place, *names: str) -> None:
    for n in names:
        if not p.file(n).exists():
            raise SystemExit(f"REFUSED: {p.file(n).name} doesn't exist yet")
        if p.real and heldout.git("status", "--porcelain", "--", str(p.file(n))):
            raise SystemExit(f"REFUSED: {p.file(n).name} isn't committed")


def new(p: fair.Place, name: str) -> Path:
    if p.file(name).exists():
        raise SystemExit(f"REFUSED: {p.file(name).name} already exists. It is never overwritten")
    return p.file(name)


def ready(p: fair.Place) -> str:
    """The results' fingerprint. Stops if a result, a program or the main version changed."""
    committed(p, "fingerprint.json")
    saved = heldout.read(p.file("fingerprint.json"))
    for n, sha in saved["files"].items():
        if heldout.sha((p.out / n).read_bytes()) != sha:
            raise SystemExit(f"STOPPED: {n} no longer matches the fingerprint")
    if heldout_score.git("diff", "--quiet", f"refs/tags/{fair.MAIN}", "--", "auditor").returncode or heldout.git("status", "--porcelain", "--", "auditor"):
        raise SystemExit(f"STOPPED: the files in auditor/ aren't those of {fair.MAIN}")
    fair.unchanged(p)
    return saved["all"]


def rows(p: fair.Place) -> dict[str, dict[str, dict]]:
    """version -> accession -> row"""
    wanted = heldout.read(p.out / "run.json")["filings"]
    return {v: {a: heldout.read(p.out / v / f"{a}.json") for a in wanted} for v in fair.VERSIONS}


def merged(results: dict[str, dict[str, dict]]) -> list[dict]:
    """Every flag once, in an order that says nothing about the versions."""
    found = defaultdict(list)
    for v in results.values():
        for f in flag_list(v):
            found[flag_id(f)].append(f)
    one = [max(same, key=lambda f: (len(f["parts"]), str(f["parts"]))) | {"id": i} for i, same in found.items()]
    return sorted(one, key=lambda f: (f["company"], int(f["check"]), f["line"], f["period"], f["id"]))


def pages(p: fair.Place, accession: str) -> tuple[Pages, Pages | None]:
    from .tune import filing
    edgar, c = fair.reader(p), next(c for c in fair.companies(p) if c["10-K"]["accession"] == accession)
    before = c.get("year before", {})
    return (Pages(load(edgar, filing(edgar, c["10-K"]))),
            Pages(load(edgar, filing(edgar, before))) if before.get("accession") and not before["problem"] else None)


def _one_filing(job: tuple) -> tuple[list[dict], list[dict]]:
    p, found = job
    this, before = pages(p, found[0]["accession"])
    return [old.row_for(f, this, before) for f in found], old.notes(found[0]["company"], found, this, before)


def sheet(p: fair.Place) -> None:
    from concurrent.futures import ProcessPoolExecutor
    seed, flags_of = ready(p), defaultdict(list)
    new(p, "flags.csv")
    for f in merged(rows(p)):
        flags_of[f["accession"]].append(f)
    with ProcessPoolExecutor(5) as pool:
        done = list(pool.map(_one_filing, [(p, found) for found in flags_of.values()]))
    table, hits = [r for a, _ in done for r in a], [n for _, b in done for n in b]
    empty = [{k: r[k] for k in ROUND_COLUMNS[:4]} | ({"label": "", "reason": ""} if r["both_found"] == "yes" else {"label": CANT_TELL, "reason": NOT_FOUND}) for r in table]
    save(p.file("flags.csv"), old.COLUMNS, table)
    save(p.file("flag-notes.csv"), NOTE_COLUMNS, hits)
    save(new(p, "round-1-blank.csv"), ROUND_COLUMNS, empty)
    save(new(p, "round-2-blank.csv"), ROUND_COLUMNS, sorted(empty, key=lambda r: (shuffled(seed, r["company"]), shuffled(seed, r["id"]))))
    print(f"{len(table)} flags to judge, {sum(r['both_found'] == 'no' for r in table)} with a number that isn't on a page, {len(hits)} search hits to read")


def blank(p: fair.Place, which: str) -> list[dict]:
    """Judging again covers every flag, also those that code had marked can't tell."""
    if which == "again":
        return [{k: r[k] for k in ROUND_COLUMNS[:4]} | {"label": "", "reason": ""} for r in rows_of(p.file("flags.csv"))]
    return rows_of(p.file(f"round-{int(which)}-blank.csv"))


def packets(p: fair.Place, which: str, parts: int, folder: Path) -> None:
    committed(p, "flags.csv", "round-1-blank.csv", "round-2-blank.csv")
    if which == "again":
        committed(p, "owner.csv")
    folder = folder / f"round-{which}"
    folder.mkdir(parents=True, exist_ok=True)
    for n, x in enumerate(judge_packets.split(rows_of(p.file("flags.csv")), blank(p, which), rows_of(p.file("flag-notes.csv")), parts, f"round {which}"), 1):
        (folder / f"packet-{n}.json").write_text(json.dumps(x, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"packet-{n}: {len(x['companies'])} companies, {sum(len(c['flags']) for c in x['companies'])} flags")


def with_quotes(given: list[dict], sheet_: list[dict], texts_of) -> list[dict]:
    """Judging again: every label needs a quote, and code confirms that it stands word for word in one of the two filings."""
    company, quotes, out = {r["id"]: r["company"] for r in sheet_}, {}, []
    for a in given:
        quote = squash(a.get("quote") or "")
        who = company.get(a["id"])
        if who not in quotes:
            quotes[who] = texts_of(who)
        if len(quote) < 8 or not any(quote in t for t in quotes[who]):
            raise SystemExit(f"REFUSED: flag {a['id']} has no quote that stands word for word in the filings")
        out.append(a | {"quote": quote})
    return out


def texts(p: fair.Place, company: str) -> list[str]:
    accession = next(c["10-K"]["accession"] for c in fair.companies(p) if c["company"] == company)
    return [squash(t) for x in pages(p, accession) if x for t, _ in x.texts]


def collect(p: fair.Place, which: str, folder: Path) -> None:
    file = new(p, f"flag-labels-{which}.csv")
    answers = [a for f in sorted((folder / f"round-{which}").glob("answer-*.json")) for a in json.loads(f.read_text(encoding="utf-8"))]
    done = judge_packets.collect(blank(p, which), answers)
    if which == "again":
        quotes = {a["id"]: a["quote"] for a in with_quotes(answers, rows_of(p.file("flags.csv")), lambda c: texts(p, c))}
        done = [r | {"quote": quotes[r["id"]]} for r in done]
    save(file, AGAIN_COLUMNS if which == "again" else ROUND_COLUMNS, done)
    print(f"{len(answers)} labels saved in {file.name}")


def combine(p: fair.Place) -> None:
    committed(p, "flags.csv", "flag-labels-1.csv", "flag-labels-2.csv")
    both = old.combined(rows_of(p.file("flags.csv")), rows_of(p.file("flag-labels-1.csv")), rows_of(p.file("flag-labels-2.csv")))
    columns = old.LABEL_COLUMNS[:-2]  # the owner's labels have a file of their own
    save(new(p, "flag-labels.csv"), columns, [{k: r[k] for k in columns} for r in both])
    print("Saved. The scores haven't been counted")


def drawn(p: fair.Place) -> list[dict]:
    """10 flags of checks-v4, and of checks-v3 only if v4 has fewer. If there are fewer than 10 in all, every one."""
    return old.ten(rows_of(p.file("flags.csv")), {flag_id(f) for f in flag_list(rows(p)[fair.MAIN])}, ready(p))


def ten_page(picked: list[dict]) -> str:
    """Nothing here gives away what the judges said."""
    def safe(text):
        return " ".join(str(text).split()).replace("<", "&lt;").replace("|", "\\|").replace("*", "\\*").replace("[", "\\[").replace("]", "\\]")

    def full(number):
        return f"{Decimal(number):,f}"
    out = [f"# {len(picked)} flags for you to judge", "", "The judges' labels are saved, and you will see them after yours. No score has been counted.", "",
           f"- **{REAL}**: the two numbers disagree by more than rounding, they are for the same item and year, and neither filing explains it",
           f"- **{OURS}**: the pages agree, a note explains the difference, a line was renamed or split, or it is rounding",
           f"- **{CANT_TELL}**: anything else. It counts as a false alarm", "", "\"Inconsistency\" doesn't mean wrongdoing. Not an audit opinion or investment advice."]
    for n, r in enumerate(picked, 1):
        others = zip(r["compared_as"].split("\n"), r["compared_quotes"].split("\n"), r["compared_links"].split("\n")) if r["compared_links"] else []
        where = "Last year's filing shows" if int(r["check"]) == 5 else f"It was compared with {safe(r['compared_with_is'])}"
        out += ["", f"## {n}. {safe(r['company'])}: {safe(r['line'])}", "",
                f"- Period: {r['period']}. Check {r['check']}",
                f"- This filing shows **{safe(r['printed_as'] or r['printed'])}**" + (f": \"{safe(r['printed_quote'])}\" ([open](<{r['printed_link']}>))" if r["printed_link"] else ""),
                f"- {where} **{full(r['compared_with'])}** in full", *(f"  - {safe(a)}: \"{safe(q)}\" ([open](<{link}>))" for a, q, link in others),
                f"- Difference in full: {full(r['difference'])}", *([f"- Not found on a page: {safe(r['not_found'])}"] if r["not_found"] else []), "- **Your label:**"]
    return "\n".join(out) + "\n"


def ten(p: fair.Place) -> None:
    committed(p, "flag-labels.csv")  # so the owner's answers can't change the judges' labels
    picked = drawn(p)
    new(p, "check-10.md").write_text(ten_page(picked), encoding="utf-8")
    print(f"Saved {len(picked)} flags in {p.file('check-10.md').name}")


def owners_rows(picked: list[dict], judges: dict[str, dict], words: list[str]) -> list[dict]:
    """Both labels side by side. Any difference between them counts as a disagreement."""
    given = {}
    for w in words:
        m = re.fullmatch(r"\s*(\d+)\s*=\s*(real|our mistake|can't tell)\s*(?::\s*(.*))?", w.replace("’", "'"), re.I | re.S)
        if not m or int(m[1]) in given:
            raise SystemExit(f"REFUSED: {w!r} isn't NUMBER = {REAL}, {OURS} or {CANT_TELL}, or that number was given twice")
        given[int(m[1])] = m[2].lower(), (m[3] or "").strip()
    if given.keys() != set(range(1, len(picked) + 1)):
        raise SystemExit(f"REFUSED: the owner has to label all {len(picked)} flags at once")
    out = []
    for n, r in enumerate(picked, 1):
        judge = judges[r["id"]]
        out.append({"number": n} | {k: r[k] for k in ("id", "company", "line", "period")} | {"owner_label": given[n][0], "owner_reason": given[n][1], "judges_label": judge["label"],
                   "judges_reason": judge["reason"], "disagreed": "yes" if given[n][0] != judge["label"] else "no"})
    return out


def owner(p: fair.Place, words: list[str]) -> None:
    committed(p, "flag-labels.csv", "check-10.md")
    for name in ("owner.csv", "owner-skipped.json"):
        new(p, name)
    if words[0] == "skip":
        heldout.save(p.file("owner-skipped.json"), {"the owner's words": words[1]})
        print("Saved that the owner went on without judging")
        return
    done = owners_rows(drawn(p), {r["id"]: r for r in rows_of(p.file("flag-labels.csv"))}, words)
    save(p.file("owner.csv"), OWNER_COLUMNS, done)
    print(f"Saved {len(done)} labels. The owner disagreed with the judges on {sum(r['disagreed'] == 'yes' for r in done)}")


def main(words: list[str]) -> int:
    csv.field_size_limit(10**9)
    p, words = fair.place(words)
    match words:
        case ["sheet"]:
            sheet(p)
        case ["packets", ("1" | "2" | "again") as which, parts, folder]:
            ready(p)
            packets(p, which, int(parts), Path(folder))
        case ["find", pattern, company]:
            accession = next(c["10-K"]["accession"] for c in fair.companies(p) if c["company"] == company)
            for name, x in zip(("this filing", old.LAST_YEAR), pages(p, accession)):
                print(f"== {name}")
                print("\n".join(f"- {t}" for t in judge_packets.find(x.texts if x else [], pattern)))
        case ["collect", ("1" | "2" | "again") as which, folder]:
            ready(p)
            collect(p, which, Path(folder))
        case ["combine"]:
            ready(p)
            combine(p)
        case ["ten"]:
            ten(p)
        case ["owner", *rest] if rest and (rest[0] != "skip" or len(rest) == 2):
            owner(p, rest)
        case _:
            raise SystemExit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
