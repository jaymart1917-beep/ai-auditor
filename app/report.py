"""Turns the results into the report's HTML. Every number links to the filing, and all filing text is escaped."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from decimal import Decimal
from html import escape

from auditor.checks import CANT, EXPLAINED, MATH_ONLY, PASS, REVIEW, Result, Test
from auditor.render import scale
from auditor.statements import NAMES, Report, Statement
from auditor.xbrl import Fact, precision
from explain.words import digits, printed_text

from . import glance

SEC = "https://www.sec.gov/"
MATH = f"{EXPLAINED}: {MATH_ONLY}"
STYLE = {PASS: "pass", EXPLAINED: "explained", MATH: "math", REVIEW: "review", CANT: "cant"}
SHOWN = {REVIEW: "Worth a look"}  # what the reader sees. A flag is a place to look, never a verdict
# From phase3/fair-results.md. Both figures always stand together.
TRACK_RECORD = ("Most flags turn out to have a normal reason. In our last test, 411 of 437 flags (94%) weren't real or couldn't be settled, and 45 of 180 reports (25%) had only flags "
                "like that. An AI judged them, and no person checked it.")
SHARED = ("<p class=\"notice\">This report covers more than one company, such as a parent and its subsidiaries. We sometimes mix their numbers up, so expect more wrong flags than usual.</p>")
MEANING = {
    EXPLAINED: "These numbers changed or differ, and the report says why.",
    MATH: "Other numbers account for these differences, but the report doesn't say why in words.",
}
QUESTIONS = {
    1: "Does what it owns equal what it owes plus the owners' share?",
    2: "Do the lines add up to their totals?",
    3: "Is the profit or loss the same everywhere?",
    4: "Does the cash at year end agree?",
    5: "Do earlier years match last year's report?",
}
ABOUT = {
    1: "Everything a company owns is paid for by debt or by its owners, so the two sides should be equal.",
    2: "Each total should equal the lines above it.",
    3: "The same profit or loss is printed in more than one place.",
    4: "The cash left after a year's payments should be the cash the company says it has.",
    5: "A 10-K also repeats earlier years. Those numbers should be the ones printed last year.",
}
SIMPLE = {1: "What it owns and what it owes", 4: "Cash at year end"}  # plainer titles for flags from these checks
STATEMENTS = {"balance": "What the company owns and owes", "income": "What it earned and spent", "cashflow": "Cash that came in and went out"}
WORDS = (
    ("10-K", "The report a public company must file with the SEC, its regulator, every year."),
    ("Balance sheet", "What the company owns and owes on one day."),
    ("Assets", "What the company owns, such as cash, buildings and money that customers owe it."),
    ("Liabilities", "What the company owes, such as loans and unpaid bills."),
    ("Equity", "What is left for the owners after the debts."),
    ("Net income", "The profit or loss after all costs and taxes."),
    ("Cash flow", "Cash that came in and went out during the year. It isn\u2019t the same as profit."),
    ("Ticker", "The short code a company\u2019s stock trades under, such as KO."),
)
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


def dollars(size: Decimal) -> str:
    """Every digit the filing gives. Always millions, never billions, so two numbers side by side are easy to compare."""
    if size >= 10**6 and size % 1000 == 0:
        return f"${(size / 10**6).normalize():,f} million"
    return f"${size.normalize():,f}"


def amount(value: Decimal, unit: str) -> str:
    size = abs(value)
    if unit == "USD":
        text = dollars(size)
    elif unit == "USD/shares":
        text = f"${size:,.2f}" if size == size.quantize(Decimal("0.01")) else f"${size.normalize():,f}"
        text += " a share"
    else:
        text = f"{size.normalize():,f}" + ("" if unit in ("", "pure") else f" {unit}")
    return (MINUS if value < 0 else "") + text


def exact(report: Report, fact: Fact) -> Fact:
    """The same number can also be written rounded in a sentence, such as "$5.3 million". The table shows the exact one."""
    same = [f for f in report.package.facts.get((fact.concept, fact.context), []) if f.unit == fact.unit]
    best = max(same, key=precision, default=fact)
    return best if precision(best) > precision(fact) and abs(best.value - fact.value) <= Decimal(10) ** -precision(fact) else fact


def units(st: Statement, report: Report) -> dict[str, int]:
    """How many zeros the filing's own page leaves off its dollars and its shares: 0, 3 or 6. Read from what is printed there."""
    out = {"USD": scale(st)[0], "shares": 0}
    for unit in out:
        votes = Counter()
        for fact in [f for row in st.rows for f in row.cells if f and f.unit == unit and f.value]:
            shown = digits(printed_text(report, fact) or "")
            if re.fullmatch(r"\d+(\.\d+)?", shown) and Decimal(shown):
                votes.update(e for e in (0, 3, 6) if Decimal(shown).scaleb(e) == abs(fact.value))
            if votes.total() >= 25:  # enough to outvote a few numbers that come from sentences
                break
        if votes:
            out[unit] = votes.most_common(1)[0][0]
    return out


def number(value: Decimal, unit: str, zeros: dict[str, int]) -> str:
    """The digits the statement prints, never rounded, with a dollar sign on money and a minus sign instead of brackets."""
    size = abs(value).scaleb(-zeros.get(unit, 0))
    text = f"{size:,.2f}" if "/" in unit and size == size.quantize(Decimal("0.01")) else f"{size.normalize():,f}"
    return f"{MINUS if value < 0 else ''}{'$' if unit.startswith('USD') else ''}{text}"


def units_text(st: Statement, zeros: dict[str, int]) -> str:
    word = {0: "", 3: " in thousands", 6: " in millions"}
    used = {f.unit for row in st.rows for f in row.cells if f}
    out = f"Dollars{word[zeros['USD']]}"
    if "USD/shares" in used and zeros["USD"]:
        out += ", except per-share amounts"
    if "shares" in used and zeros["shares"] != zeros["USD"]:
        out += f". Share counts{word[zeros['shares']] or ' in full'}"
    return out


def flags(results: list[Result]) -> list[tuple[int, Test]]:
    """Needs review first, then Explained with a quote, then by math only. Inside each group, the checks' own order."""
    order = [REVIEW, EXPLAINED, MATH]
    found = [(r.number, t) for r in results for t in r.tests if t.shown in order]
    return sorted(found, key=lambda x: order.index(x[1].shown))


def tally(results: list[Result]) -> Counter:
    return Counter(t.shown for r in results for t in r.tests)


def summary(results: list[Result]) -> str:
    """The outcome in one sentence, built only from the checks' labels."""
    count = tally(results)
    done, look = sum(count.values()) - count[CANT], count[REVIEW]
    if not done:
        return "None of the numbers in this report could be checked."
    if look:
        return f"{look:,} of the {many(done, 'number')} we checked {'is' if look == 1 else 'are'} worth a look."
    return f"Nothing stands out: the {many(done, 'number')} we checked {'agrees or is' if done == 1 else 'agree or are'} explained."


def _meter(results: list[Result]) -> str:
    """The outcomes as a bar and a count for each. Math only is always counted apart."""
    count = tally(results)
    parts = [(PASS, "Match"), (EXPLAINED, "Explained"), (MATH, "Explained by math only"), (REVIEW, "Worth a look"), (CANT, "Couldn\u2019t check")]
    parts = [(STYLE[k], name, count[k]) for k, name in parts if count[k] or k in (PASS, REVIEW)]
    bar = "".join(f'<span class="{style}" data-grow="{n}"></span>' for style, _, n in parts if n)
    return (f'<div class="meter" aria-hidden="true">{bar}</div><dl class="counts">'
            + "".join(f'<div class="{style}"><dt>{name}</dt><dd>{n:,}</dd></div>' for style, name, n in parts) + "</dl>")


def _glance(report: Report) -> str:
    cards = ""
    for f in glance.figures(report):
        f.facts = [exact(report, x) for x in f.facts]
        bars = ""
        if len(f.facts) > 1 and min(f.values) >= 0 < max(f.values):
            bars = '<div class="bars" aria-hidden="true">' + "".join(
                f'<span><span class="bar" data-tall="{round(100 * x.value / max(f.values))}"></span>{x.context.end.year}</span>' for x in reversed(f.facts)) + "</div>"
        cards += (f'<div class="card"><p class="what">{f.name}</p><p class="big">{link(report.link(f.facts[0]), glance.short(f.facts[0].value), "Open this number in the filing")}</p>'
                  f'<p class="small">{glance.change(f.values)}</p>{bars}<p class="small line">In the report: {escape(plain(f.line))}</p></div>')
    return (f'<section id="glance" tabindex="-1"><h2>The company at a glance</h2><p class="small">Rounded. The exact numbers are in the statements below.</p>'
            f'<div class="cards">{cards}</div></section>') if cards else ""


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
        cells.append(("This year\u2019s report" if test.parts and test.parts[0].label == LAST_YEAR else plain(test.printed.label), term(test.printed)))
    if len(test.parts) == 1:
        part = test.parts[0]
        cells.append(("Last year\u2019s report" if part.label == LAST_YEAR else plain(part.label), term(part, part.weight)))
    elif test.parts:
        total = sum((p.weight * p.fact.value for p in test.parts), Decimal(0))
        cells.append(("Its lines add up to", escape(amount(total, test.printed.fact.unit))))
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
    out = f"<p>{escape(str(entry.get('meaning') or entry.get('explanation') or test.note or 'These two numbers are not the same.'))}</p>"
    if entry.get("reason") and str(entry["reason"]) not in f"{entry.get('meaning')} {entry.get('explanation')}":
        who = "Possible reason, suggested by the AI and not confirmed" if entry.get("source") == "ai" else "What the checks found"
        out += f'<p class="reason"><strong>{who}:</strong> {escape(str(entry["reason"]))}</p>'
    if entry.get("problem"):
        out += f'<p class="small">{escape(str(entry["problem"]))}</p>'
    quotes = {q.text: q.url for q in test.evidence}
    for q in entry.get("quotes") or []:
        quotes.setdefault(str(q["text"]), str(q["url"]))
    if not quotes:
        return out + '<p class="small">We found no sentence in the report about this.</p>'
    return out + "".join(f'<blockquote><p>\u201c{escape(text)}\u201d</p>{link(url, "See it in the report")}</blockquote>'
                         for text, url in quotes.items())


def _title(test: Test) -> tuple[str, str]:
    """"Balance sheet: Goodwill" becomes the line's name and where it is."""
    where, _, line = test.name.partition(": ")
    return (plain(line), where) if where in NAMES.values() and line else (plain(test.name), "")


def _sentence(test: Test, report: Report) -> str:
    """What doesn't line up, in one line."""
    if not test.printed or not test.parts:
        return test.note
    side, unit = _side(test, report), test.printed.fact.unit
    here, there = amount(side * test.printed.fact.value, unit), amount(side * sum((p.weight * p.fact.value for p in test.parts), Decimal(0)), unit)
    if test.parts[0].label == LAST_YEAR:
        return f"Last year\u2019s report said {there}. This year\u2019s says {here}."
    return f"The report says {here}, but its lines add up to {there}." if len(test.parts) > 1 else f"One place says {here}. Another says {there}."


def _flag(n: int, test: Test, entry: dict, report: Report, last_year: Report | None) -> str:
    line, where = _title(test)
    line = SIMPLE.get(n, line)
    when = ", ".join(filter(None, (where, day(test.period.end) if test.period else "")))
    return (f'<details class="flag {STYLE[test.shown]}"><summary><span class="name">{escape(line)}</span> <span class="when">{escape(when)}</span>'
            f'<span class="says">{escape(_sentence(test, report))}</span><span class="more">Details</span></summary><div class="body">'
            f"{_pair(test, report, last_year)}{_explanation(test, entry)}</div></details>")


def shared(report: Report) -> bool:
    """One 10-K can hold the statements of a parent and of its subsidiaries. The checks are known to mix them up."""
    return any(axis == "dei_LegalEntityAxis" for st in report.statements for row in st.rows for axis, _ in row.dims)


def _flags(results, entries, report, last_year, offer_ai: bool) -> str:
    found = flags(results)
    explained, groups = match(found, entries), {}
    for (n, t), e in zip(found, explained):
        groups.setdefault(t.shown, []).append(_flag(n, t, e, report, last_year))
    out = ""
    if looks := groups.get(REVIEW):
        rest = f'<details class="all"><summary>Show {len(looks) - FEW} more</summary>{"".join(looks[FEW:])}</details>' if looks[FEW:] else ""
        out = (f'<h2>{label(REVIEW)} <span class="count">{len(looks)}</span></h2><p>These numbers don\u2019t line up, and we found no clear reason. '
               f'Open one to see both numbers.</p>{SHARED if shared(report) else ""}{"".join(looks[:FEW])}{rest}<p class="small record">{TRACK_RECORD}</p>')
    for shown, title in ((EXPLAINED, "Explained in the report"), (MATH, "Explained by math only, no note found")):
        if group := groups.get(shown):
            out += (f'<details class="fold"><summary>{title} <span class="count">{len(group)}</span></summary><p class="small">{MEANING[shown]}</p>'
                    f'{"".join(group)}</details>')
    if offer_ai and looks:  # the AI is only asked about these
        out += ('<div class="ai"><button type="button" id="ask-ai" class="quiet">Ask the AI on this PC for possible reasons</button>'
                '<p class="small" id="ai-note" role="status">Optional and slow. It can suggest a reason, but it can\'t change a label or a number.</p></div>')
    return f'<section id="flags" tabindex="-1">{out}</section>'


def _line(test: Test, report: Report, last_year: Report | None) -> str:
    side = _side(test, report)

    def term(t):
        return link(_source(t, report, last_year), amount(side * t.fact.value, t.fact.unit))

    numbers = term(test.printed) if test.printed else ""
    if test.parts:
        numbers += " vs. " + " ".join(f"{sign} {link(_source(p, report, last_year), text)}".strip() for p, sign, text in _signed(test, side))
    when = day(test.period.end) if test.period else ""
    return (f'<tr><th scope="row">{escape(": ".join(filter(None, reversed(_title(test)))))}<span class="when">{when}</span></th><td>{numbers}</td>'
            f"<td>{label(test.shown)}{f'<br>{escape(test.note)}' if test.note else ''}</td></tr>")


def _outcome(tests: list[Test]) -> str:
    """How one check went, in a few words. A flag comes first, then what couldn't be checked."""
    count = Counter(t.shown for t in tests)
    if count[REVIEW]:
        return f'<span class="outcome review">{count[REVIEW]} worth a look</span>'
    if not tests or count[CANT] == len(tests):
        return '<span class="outcome">Couldn\u2019t check</span>'
    parts = ["Yes"]
    if count[EXPLAINED] + count[MATH]:
        parts.append(f"{count[EXPLAINED] + count[MATH]} explained")
    if count[CANT]:
        parts.append(f"{count[CANT]} not checked")
    return f'<span class="outcome">{", ".join(parts)}</span>'


def _checks(results, report, last_year) -> str:
    out = ""
    for r in results:
        why = Counter(t.note for t in r.tests if t.label == CANT) or ({r.summary: 1} if r.label == CANT else {})
        reasons = "".join(f"<li>{escape(note)}{f' ({n} times)' if n > 1 else ''}</li>" for note, n in sorted(why.items(), key=lambda x: -x[1]))
        reasons = f'<p>Couldn\'t check:</p><ul>{reasons}</ul>' if reasons else ""
        rows = "".join(_line(t, report, last_year) for t in sorted(r.tests, key=lambda t: t.label == PASS))
        table = (f'<div class="wide" tabindex="0" role="region" aria-label="Numbers in check {r.number}"><table class="tests"><tbody>{rows}</tbody></table></div>'
                 if r.tests else "")
        # A check that stopped early can have passing parts, so its own label decides.
        outcome = '<span class="outcome">Couldn\u2019t check</span>' if r.label == CANT else _outcome(r.tests)
        out += (f'<details class="fold"><summary>{escape(QUESTIONS[r.number])}{outcome}</summary><div class="inside"><p class="small">{ABOUT[r.number]}</p>'
                f"{reasons}{table}</div></details>")
    return f'<section id="checks" tabindex="-1"><h2>What we checked</h2>{out}</section>'


def _statement(st: Statement, report: Report, review: set[int]) -> str:
    zeros = units(st, report)
    head = "".join(f'<th scope="col" class="n">{day(c.end)}</th>' for c in st.columns)
    rows = ""
    for row in st.rows:
        cells = ""
        for i, fact in enumerate(row.cells):
            mark = ' class="n marked"' if id(fact) in review else ' class="n"'
            if fact:
                best = exact(report, fact)
                shown = -best.value if row.shown(i) == -fact.value else best.value
                cells += f"<td{mark}>{link(report.link(best), number(shown, best.unit, zeros), 'Open this number in the filing')}</td>"
            else:
                cells += "<td></td>"
        kind = "head" if row.is_heading else "total" if row.is_total else ""
        rows += f'<tr class="{kind}"><th scope="row" class="d{min(row.depth, 6)}">{escape(row.label)}</th>{cells}</tr>'
    key = " Shaded numbers are worth a look." if any(id(c) in review for row in st.rows for c in row.cells if c) else ""
    view = f" {link(st.sec_view, 'See the SEC’s own version')}" if st.sec_view else ""
    return (f'<details class="fold" id="{st.kind}"><summary>{NAMES[st.kind]}<span class="outcome">{STATEMENTS[st.kind]}</span></summary><div class="inside">'
            f'<p class="small">{units_text(st, zeros)}. Click any blue number to see it in the report.{key}{view}</p><input class="find" type="search" placeholder="Find a line, such as cash" aria-label="Find a line in the {NAMES[st.kind].lower()}">'
            f'<p class="small none" hidden>No line has that in its name.</p><div class="wide" tabindex="0" role="region" aria-label="{NAMES[st.kind]}">'
            f'<table class="statement"><thead><tr><th scope="col"><span class="unseen">Line</span></th>{head}</tr></thead><tbody>{rows}</tbody></table></div></div></details>')


def page(report: Report, last_year: Report | None, results: list[Result], entries: list[dict] = (), notice: str = "",
         offer_ai: bool = False, offline: bool = False) -> str:
    f = report.filing
    review = {id(t.printed.fact) for r in results for t in r.tests if t.label == REVIEW and t.printed}
    missing = [NAMES[k] for k in NAMES if k not in {s.kind for s in report.statements}]
    if missing:
        notice = f"{notice} Not found in this filing's data: {', '.join(missing)}.".strip()
    if offline:
        notice = f"{notice} Offline: this is the newest 10-K saved on this PC, and a newer one may exist.".strip()
    earlier = f"<li>{link(last_year.filing.doc_url, 'Open last year’s')}</li>" if last_year else ""
    return f"""<header class="top"><h1 tabindex="-1">{escape(f.company)}</h1>
<p class="small">Yearly report ({escape(f.form)}) for the year ended {escape(day(f.period))}</p>
<p class="summary">{escape(summary(results))}</p>
{_meter(results)}
<ul class="links"><li>{link(f.doc_url, "Open the report")}</li>{earlier}</ul>
{f'<p class="notice">{escape(notice)}</p>' if notice else ""}</header>
{_flags(results, entries, report, last_year, offer_ai)}
{_glance(report)}
{_checks(results, report, last_year)}
<section id="numbers" tabindex="-1"><h2>The numbers</h2>{"".join(_statement(s, report, review) for s in report.statements)}</section>
<section id="words" tabindex="-1"><details class="fold"><summary>What do these words mean?</summary><dl class="inside words">{"".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in WORDS)}</dl></details></section>
<footer class="small"><p>We only test whether numbers agree with each other. That doesn\u2019t prove a report is right, and a flag doesn\u2019t prove a problem.</p>
<p>Not an audit opinion or investment advice.</p></footer>"""
