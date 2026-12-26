"""Turns the results into the report's HTML. Every number links to the filing, and all filing text is escaped."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from decimal import Decimal
from html import escape

from auditor.checks import CANT, EXPLAINED, MATH_ONLY, PASS, REVIEW, TITLES, Result, Test, money
from auditor.render import number, scale
from auditor.statements import NAMES, Report, Statement

SEC = "https://www.sec.gov/"
MATH = f"{EXPLAINED}: {MATH_ONLY}"
STYLE = {PASS: "pass", EXPLAINED: "explained", MATH: "math", REVIEW: "review", CANT: "cant"}
SHOWN = {REVIEW: "Worth a look"}  # what the reader sees. A flag is a place to look, never a verdict
# From phase3/fair-results.md. Both figures always stand together.
TRACK_RECORD = ("In the final test, 411 of 437 flags (94%) turned out to be explained, the app's own mistake or unclear, and 45 of 180 filings (25%) had only flags like that. "
                "An AI judged those flags, and no person checked it.")
MEANING = {
    REVIEW: "These numbers don't line up, and the app found no confirmed reason. That often has an ordinary explanation, so open both numbers and see.",
    EXPLAINED: "The numbers changed or differ, and the filing's own words back up the reason.",
    MATH: "The numbers account for the difference, but no sentence in the filing explains it.",
}
ABOUT = {
    1: "What the company owns should equal what it owes plus what belongs to its owners.",
    2: "The lines in each statement should add up to the totals it prints.",
    3: "Net income should be the same on every statement that shows it.",
    4: "Cash at the end of the cash flow statement should match cash on the balance sheet.",
    5: "Last year's numbers in this filing should match the ones in last year's filing.",
}
LAST_YEAR = "Last year's filing"  # how check 5 names the number it compares with
MINUS = "\u2212"
FEW = 5  # longer lists start partly folded, so the page stays short


def day(when) -> str:
    try:
        when = date.fromisoformat(when) if isinstance(when, str) else when
    except ValueError:
        return when
    return f"{when:%B} {when.day}, {when.year}"


def many(n: int, one: str, more: str = "") -> str:
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def plain(name: str) -> str:
    """A line the filing doesn't name shows its data tag. "RestrictedCashNoncurrent" becomes "Restricted cash noncurrent"."""
    if not re.fullmatch(r"(?:[A-Z][a-z]+){2,}", name):
        return name
    first, *rest = re.findall(r"[A-Z][a-z]+", name)
    return " ".join([first, *(w.lower() for w in rest)])


def link(url: str | None, text: str, title: str = "") -> str:
    """`text` is plain text. Only SEC pages are ever linked."""
    if not (url or "").startswith(SEC):
        return escape(text)
    tip = f' title="{escape(title)}"' if title else ""
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer"{tip}>{escape(text)}</a>'


def amount(value: Decimal, unit: str) -> str:
    size = abs(value)
    if unit == "USD":
        text = f"${money(size)}"
    elif unit == "USD/shares":
        text = f"${size:,.2f}" if size == size.quantize(Decimal("0.01")) else f"${size.normalize():,f}"
        text += " a share"
    else:
        text = f"{size.normalize():,f}" + ("" if unit in ("", "pure") else f" {unit}")
    return (MINUS if value < 0 else "") + text


def flags(results: list[Result]) -> list[tuple[int, Test]]:
    """Needs review first, then Explained with a quote, then by math only. Inside each group, the checks' own order."""
    order = [REVIEW, EXPLAINED, MATH]
    found = [(r.number, t) for r in results for t in r.tests if t.shown in order]
    return sorted(found, key=lambda x: order.index(x[1].shown))



def tally(results: list[Result]) -> Counter:
    return Counter(t.shown for r in results for t in r.tests)


def headline(results: list[Result]) -> str:
    count = tally(results)
    if not sum(count.values()) - count[CANT]:
        return "Nothing could be checked"
    return f"{many(count[REVIEW], 'number is', 'numbers are')} worth a look" if count[REVIEW] else "Nothing needs a closer look"


def summary(results: list[Result]) -> str:
    """The outcome in plain sentences, built only from the checks' labels."""
    count = tally(results)
    done = sum(count.values()) - count[CANT]
    if not done:
        return "None of the five checks could be made on this filing."
    out = [f"The app compared {many(done, 'pair')} of numbers, and {count[PASS]:,} match."]
    inside = sum(t.label == REVIEW for r in results if r.number != 5 for t in r.tests)
    changed = count[REVIEW] - inside
    if inside:
        out.append(f"{inside:,} {'does' if inside == 1 else 'do'}n't line up inside this filing.")
    if changed:
        out.append(f"{changed:,} changed since last year's filing with no confirmed reason.")
    blocked = [str(r.number) for r in results if r.label == CANT]
    if blocked:
        out.append(f"Check{'s' if len(blocked) > 1 else ''} {' and '.join(blocked)} couldn't be completed.")
    return " ".join(out)


def _tiles(results: list[Result]) -> str:
    count = tally(results)
    shown = [(PASS, "Match"), (REVIEW, SHOWN[REVIEW]), (EXPLAINED, "Explained by the filing"), (MATH, "Explained by math only, no note found"), (CANT, "Couldn't check")]
    return '<dl class="tiles">' + "".join(f'<div class="{STYLE[k]}"><dt>{escape(name)}</dt><dd>{count[k]:,}</dd></div>'
                                          for k, name in shown if count[k] or k in (PASS, REVIEW)) + "</dl>"


def label(shown: str) -> str:
    return f'<span class="label {STYLE[shown]}">{escape(SHOWN.get(shown, shown))}</span>'


def _source(term, report: Report, last_year: Report | None) -> str | None:
    filing = last_year if term.label == LAST_YEAR and last_year else report
    return filing.link(term.fact)


def _side(test: Test, report: Report) -> int:
    """-1 if the company prints this line with the opposite sign to its data. Both years' figures are then shown as printed."""
    if not test.printed or len(test.parts) != 1 or test.parts[0].label != LAST_YEAR:
        return 1
    return next((-1 for st in report.statements for row in st.rows if row.negate and any(c is test.printed.fact for c in row.cells)), 1)


def _signed(test: Test, side: int = 1) -> list[tuple]:
    """The parts of a sum, each with one plus or minus sign: "− $5M", never "+ −$5M"."""
    out = []
    for n, p in enumerate(test.parts):
        value = side * p.weight * p.fact.value
        out.append((p, MINUS if value < 0 else "+" if n else "", amount(abs(value), p.fact.unit)))
    return out


def _pair(test: Test, report: Report, last_year: Report | None) -> str:
    """Both numbers and the difference. A sum is followed by the numbers it is made of."""
    side = _side(test, report)

    def term(t, weight=1):
        return link(_source(t, report, last_year), amount(side * weight * t.fact.value, t.fact.unit), "Open this number in the filing")

    cells, made_of = [], ""
    if test.printed:
        cells.append(("This filing" if test.parts and test.parts[0].label == LAST_YEAR else test.printed.label, term(test.printed)))
    if len(test.parts) == 1:
        part = test.parts[0]
        cells.append((part.label, term(part, part.weight)))
    elif test.parts:
        total = sum((p.weight * p.fact.value for p in test.parts), Decimal(0))
        cells.append(("Its parts add up to", escape(amount(total, test.printed.fact.unit))))
        made_of = '<p class="parts">' + " ".join(
            f"{sign} {link(_source(p, report, last_year), text)} <span>{escape(plain(p.label))}</span>" for p, sign, text in _signed(test)) + "</p>"
    if test.difference is not None and test.printed:
        cells.append(("Difference", escape(amount(side * test.difference, test.printed.fact.unit))))
    return ('<dl class="pair">' + "".join(f"<div><dt>{escape(a)}</dt><dd>{b}</dd></div>" for a, b in cells) + "</dl>" if cells else "") + made_of


def _key(check, name, period, shown) -> tuple:
    return int(check), str(name), str(period or ""), str(shown)


def match(found: list[tuple[int, Test]], entries: list[dict]) -> list[dict]:
    """The explanation for each flag. One that fits no flag, or carries another label, is ignored."""
    waiting: dict[tuple, list[dict]] = {}
    for e in entries:
        try:
            waiting.setdefault(_key(e["check"], e["test"], e.get("period"), e["label"]), []).append(e)
        except (KeyError, TypeError, ValueError):
            continue
    out = []
    for n, t in found:
        same = waiting.get(_key(n, t.name, t.period.end if t.period else "", t.shown))
        out.append(same.pop(0) if same else {})
    return out


def _explanation(test: Test, entry: dict) -> str:
    out = f"<p>{escape(str(entry.get('explanation') or test.note or 'These two numbers are not the same.'))}</p>"
    if entry.get("reason") and str(entry["reason"]) not in str(entry.get("explanation")):
        who = "Possible reason, suggested by the AI and not confirmed" if entry.get("source") == "ai" else "What the checks found"
        out += f'<p class="reason"><strong>{who}:</strong> {escape(str(entry["reason"]))}</p>'
    if entry.get("problem"):
        out += f'<p class="small">{escape(str(entry["problem"]))}</p>'
    quotes = {q.text: q.url for q in test.evidence}
    for q in entry.get("quotes") or []:
        quotes.setdefault(str(q["text"]), str(q["url"]))
    if not quotes:
        return out + '<p class="small">No supporting passage found.</p>'
    return out + "".join(f'<blockquote><p>\u201c{escape(text)}\u201d</p>{link(url, "See it in the filing")}</blockquote>'
                         for text, url in quotes.items())


def _flag(n: int, test: Test, entry: dict, report: Report, last_year: Report | None, opened: bool) -> str:
    when = f' <span class="when">{day(test.period.end)}</span>' if test.period else ""
    head = f'{label(test.shown)} <span class="name">{escape(test.name)}</span>{when}'
    return (f'<details class="flag {STYLE[test.shown]}"{" open" if opened else ""}><summary>{head}</summary><div class="body">'
            f'{_pair(test, report, last_year)}{_explanation(test, entry)}<p class="small">From check {n}. {ABOUT[n]}</p>'
            "</div></details>")


def _flags(results, entries, report, last_year, offer_ai: bool) -> str:
    found = flags(results)
    if not found:
        return '<section id="flags" tabindex="-1"><h2>What stood out</h2><p>Nothing. Every pair of numbers that could be compared matches.</p></section>'
    out, explained = "", match(found, entries)
    for shown in (REVIEW, EXPLAINED, MATH):
        group = [(n, t, e) for (n, t), e in zip(found, explained) if t.shown == shown]
        if group:
            items = [_flag(n, t, e, report, last_year, len(group) <= 3 or shown == REVIEW and i == 0) for i, (n, t, e) in enumerate(group)]
            keep = len(items) if len(items) <= FEW else FEW if shown == REVIEW else 0
            more = f"See {len(items) - keep} more" if keep else f"See all {len(items)}"
            rest = f'<details class="all"><summary>{more}</summary>{"".join(items[keep:])}</details>' if items[keep:] else ""
            record = f'<p class="record">{TRACK_RECORD}</p>' if shown == REVIEW else ""
            out += (f'<h3>{escape(SHOWN.get(shown, shown))} <span class="count">{len(group)}</span></h3><p class="small">{MEANING[shown]}</p>{record}'
                    f'{"".join(items[:keep])}{rest}')
    offer = ('<div class="ai"><button type="button" id="ask-ai" class="quiet">Ask the AI on this PC for possible reasons</button>'
             '<p class="small" id="ai-note" role="status">Optional and slow. It can suggest a reason, but it can\'t change a label or a number.</p></div>'
             if offer_ai and found[0][1].label == REVIEW else "")  # the AI is only asked about these
    sums = ("<p class=\"small\">In sums, signs follow the company's data, so a number the page prints in brackets may appear without a minus sign.</p>"
            if any(len(t.parts) > 1 for _, t in found) else "")
    return f'<section id="flags" tabindex="-1"><h2>What stood out</h2>{out}{sums}{offer}</section>'


def _line(test: Test, report: Report, last_year: Report | None) -> str:
    side = _side(test, report)

    def term(t):
        return link(_source(t, report, last_year), amount(side * t.fact.value, t.fact.unit))

    numbers = term(test.printed) if test.printed else ""
    if test.parts:
        numbers += " vs. " + " ".join(f"{sign} {link(_source(p, report, last_year), text)}".strip() for p, sign, text in _signed(test, side))
    when = day(test.period.end) if test.period else ""
    return (f'<tr><th scope="row">{escape(test.name)}<span class="when">{when}</span></th><td>{numbers}</td>'
            f"<td>{label(test.shown)}{f'<br>{escape(test.note)}' if test.note else ''}</td></tr>")


def _checks(results, report, last_year) -> str:
    out = ""
    for r in results:
        why = Counter(t.note for t in r.tests if t.label == CANT)
        reasons = "".join(f"<li>{escape(note)}{f' ({n} times)' if n > 1 else ''}</li>" for note, n in why.most_common())
        reasons = f'<div class="why"><p>Couldn\'t check:</p><ul>{reasons}</ul></div>' if reasons else ""
        text = "" if r.label == CANT and r.summary in why else f'<p class="small">{escape(r.summary)}</p>'
        rows = "".join(_line(t, report, last_year) for t in sorted(r.tests, key=lambda t: t.label == PASS))
        table = (f'<details class="all"><summary>See {many(len(r.tests), "comparison")}</summary><div class="wide" tabindex="0" role="region" '
                 f'aria-label="Comparisons in check {r.number}"><table class="tests"><tbody>{rows}</tbody></table></div></details>') if r.tests else ""
        out += (f'<li><div class="check"><h3>{escape(TITLES[r.number])}</h3>{label(r.shown)}</div>'
                f"<p>{ABOUT[r.number]}</p>{text}{reasons}{table}</li>")
    return f'<section id="checks" tabindex="-1"><h2>The five checks</h2><ol class="checks">{out}</ol></section>'


def _statement(st: Statement, report: Report, review: set[int]) -> str:
    exp, unit = scale(st)
    head = "".join(f'<th scope="col" class="n">{day(c.end)}</th>' for c in st.columns)
    rows = ""
    for row in st.rows:
        cells = ""
        for i, fact in enumerate(row.cells):
            mark = ' class="n marked"' if id(fact) in review else ' class="n"'
            cells += f"<td{mark}>" + (link(report.link(fact), number(row.shown(i), fact.unit, exp), "Open this number in the filing") if fact else "") + "</td>"
        kind = "head" if row.is_heading else "total" if row.is_total else ""
        rows += f'<tr class="{kind}"><th scope="row" class="d{min(row.depth, 6)}">{escape(row.label)}</th>{cells}</tr>'
    key = " Shaded numbers are worth a look." if any(id(c) in review for row in st.rows for c in row.cells if c) else ""
    view = f" {link(st.sec_view, 'See the SEC’s own version')}" if st.sec_view else ""
    return (f'<section id="{st.kind}" tabindex="-1"><h2>{NAMES[st.kind]}</h2><p class="small">{unit}.{view}{key}</p><details class="all"{" open" if key else ""}><summary>See {many(len(st.rows), "line")}</summary><div class="wide" tabindex="0" '
            f'role="region" aria-label="{NAMES[st.kind]}"><table class="statement"><thead><tr><th scope="col">Line</th>{head}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div></details></section>")


def page(report: Report, last_year: Report | None, results: list[Result], entries: list[dict] = (), notice: str = "",
         offer_ai: bool = False, offline: bool = False) -> str:
    f = report.filing
    review = {id(t.printed.fact) for r in results for t in r.tests if t.label == REVIEW and t.printed}
    missing = [NAMES[k] for k in NAMES if k not in {s.kind for s in report.statements}]
    if missing:
        notice = f"{notice} Not found in this filing's data: {', '.join(missing)}.".strip()
    if offline:
        notice = f"{notice} Offline: this is the newest 10-K saved on this PC, and a newer one may exist.".strip()
    earlier = f"<li>{link(last_year.filing.doc_url, f'Last year’s 10-K ({day(last_year.filing.period)})')}</li>" if last_year else ""
    jump = "".join(f'<li><a href="#{k}">{v}</a></li>' for k, v in
                   [("flags", "What stood out"), ("checks", "The five checks"), *((s.kind, NAMES[s.kind]) for s in report.statements)])
    return f"""<header class="top"><p class="kicker">{escape(f.ticker)} · {escape(f.form)}</p><h1 tabindex="-1">{escape(f.company)}</h1>
<p>Year ended {escape(day(f.period))}. Filed {escape(day(f.filed))}.</p>
<ul class="links"><li>{link(f.doc_url, "Open the 10-K")}</li>{earlier}</ul>
<p class="headline {"review" if review else "calm"}">{escape(headline(results))}</p>
<p class="summary">{escape(summary(results))}</p>
{_tiles(results)}
<p class="small">The app only tests whether numbers agree with each other. Matching numbers don't prove that a filing is right.</p>
{f'<p class="notice">{escape(notice)}</p>' if notice else ""}</header>
<nav aria-label="Parts of this report"><ul>{jump}</ul></nav>
{_flags(results, entries, report, last_year, offer_ai)}
{_checks(results, report, last_year)}
{"".join(_statement(s, report, review) for s in report.statements)}
<footer><p>Not an audit opinion or investment advice.</p><p class="small">Click any number to open it in the filing. A blank means the filing gives no number there.</p></footer>"""
