"""Scores saved DQC results on the tuning set, by the rules fixed in PHASE3.md.

    python -m phase3.dqc_score
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from decimal import Decimal

from auditor.checks import Auditor
from auditor.statements import load

from . import plant
from .ai import feeds
from .choose import HERE
from .dqc_tune import OUT, number_rules
from .tune import TuningOnly, filing, tuning


def family(finding: dict) -> str:
    return finding["rule"].split(".")[2][-4:]


def numbers_only(findings: list[dict]) -> list[dict]:
    wanted = number_rules()
    return [f for f in findings if family(f) in wanted]


def same(finding: dict) -> tuple[str, str]:
    """A finding without its file name and line, which differ between a filing and its copy."""
    return finding["rule"], re.sub(r"\s*-?\s*\S+_htm\.xml.*$", "", finding["message"])


def in_any_order(finding: dict) -> tuple[str, tuple]:
    """DQC lists a number's dimensions in a different order from run to run, so the same finding can be worded and punctuated differently."""
    rule, message = same(finding)
    return rule, tuple(sorted(w.strip(",:") for w in message.split()))


def names(message: str, concept: str, value: Decimal) -> bool:
    """The message gives both the line's tag and its number."""
    if not re.search(rf"(?<![A-Za-z0-9]){re.escape(concept.split('_')[-1])}(?![A-Za-z0-9])", message):
        return False
    found = re.findall(r"(?<![\w.,])-?\d[\d,]*(?:\.\d+)?", message)
    return any(Decimal(n.replace(",", "")) == value for n in found)


def new_findings(unchanged: list[dict], copy: list[dict]) -> list[dict]:
    left = Counter(map(same, unchanged))
    out = []
    for f in copy:
        if left[same(f)]:
            left[same(f)] -= 1
        else:
            out.append(f)
    return out


def caught(report, p: plant.Plant, new: list[dict]) -> bool:
    lines = {p.concept: Decimal(p.now)}
    st = next(s for s in report.statements if s.kind == p.statement)
    for concept in feeds(report, p.statement, p.concept) - {p.concept}:
        if fact := st.find(concept, 0):
            lines[concept] = fact.value
    return any(names(f["message"], c, v) for f in new for c, v in lines.items())


def saved(what: str) -> dict[str, dict]:
    return {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted((OUT / what).glob("*.json"))}


def main() -> int:
    lines = ["DQC rules v31.0.9 on the tuning set"]
    base = saved("unchanged")
    ran = {a: r for a, r in base.items() if "findings" in r}
    lines.append(f"filings with no known corrections: {len(base)}, couldn't run {len(base) - len(ran)}")
    lines.append(f"  flagged by any rule: {sum(bool(r['findings']) for r in ran.values())} of {len(ran)}")
    flagged = [r for r in ran.values() if numbers_only(r["findings"])]
    lines.append(f"  flagged by a number-comparing rule: {len(flagged)} of {len(ran)}")
    count = Counter(family(f) for r in ran.values() for f in numbers_only(r["findings"]))
    lines.append("  number-comparing findings by rule: " + ", ".join(f"{k} x{v}" for k, v in count.most_common()))
    corrected = {a: r for a, r in saved("corrected").items()}
    lines.append(f"corrected filings: {len(corrected)}, couldn't run {sum('findings' not in r for r in corrected.values())}, "
                 f"flagged by a number-comparing rule {sum(bool(numbers_only(r.get('findings', []))) for r in corrected.values())}")
    edgar, companies = TuningOnly(), {c["10-K"]["accession"]: c for c in tuning()}
    results = {}
    for what in ("copies", "numbers"):
        c = Counter()
        for a, r in saved(what).items():
            if "findings" not in r or a not in ran:
                c["couldn't run"] += 1
                continue
            p = plant.Plant(**r["plant"])
            report = load(edgar, filing(edgar, companies[a]["10-K"]))
            both = numbers_only(ran[a]["findings"]), numbers_only(r["findings"])
            hit = caught(report, p, new_findings(*both))
            results.setdefault(a, {})[what] = (sorted(map(in_any_order, both[1])), hit)
            c["caught" if hit else "missed"] += 1
        lines.append(f"{what}: one planted error each in {sum(c.values())} filings, number-comparing rules: {dict(c)}")
    pairs = [r for r in results.values() if len(r) == 2]
    lines.append(f"same number-comparing findings when only those rules run: {sum(r['copies'] == r['numbers'] for r in pairs)} of {len(pairs)}")
    text = "\n".join(lines)
    (HERE / "dqc-tuning.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
