"""Runs the five checks on every Phase 2 company from cached files and writes one page of results."""
from __future__ import annotations

import sys
from collections import Counter
from html import escape

from .checks import CANT, PASS, TITLES, Auditor, Result, money
from .download import COMPANIES
from .edgar import ROOT, Edgar, EdgarError
from .render import CSS
from .statements import Report, load

COLORS = {"Pass": "#1a7f4b", "Explained": "#1f5fbf", "Needs review": "#b54708", "Couldn't check": "#667085"}


def audit(edgar: Edgar, ticker: str) -> tuple[Report, Report | None, list[Result]]:
    filings = edgar.annual_reports(ticker, 2)
    report = load(edgar, filings[0])
    last_year = load(edgar, filings[1]) if len(filings) > 1 else None
    return report, last_year, Auditor(report, last_year).run()


def _amount(value, unit: str) -> str:
    return money(value) if unit == "USD" else f"{value.normalize():,f}"


def _test(test, report: Report, last_year: Report | None) -> str:
    def term(t, source):
        return f'<a href="{escape(source.link(t.fact))}" target="_blank" rel="noopener">{_amount(t.fact.value, t.fact.unit)}</a>'

    math = ""
    if test.printed:
        math = term(test.printed, report)
    if test.parts:
        source = last_year if test.parts[0].label == "Last year's filing" else report
        math += " vs. " + " ".join(f"{'−' if p.weight < 0 else '+'} {term(p, source)}" for p in test.parts).lstrip("+ ")
    quotes = "".join(f'<br>“{escape(q.text)}” <a href="{escape(q.url)}" target="_blank" rel="noopener">Passage</a>'
                     for q in test.evidence)
    when = f"{test.period.end:%b %d, %Y}" if test.period else ""
    return (f"<tr><td>{escape(test.name)}</td><td>{when}</td><td>{math}</td>"
            f"<td><strong>{test.shown}</strong>{': ' if test.note else ''}{escape(test.note)}{quotes}</td></tr>")


def page(results: list) -> str:
    head = "".join(f"<th>{n}. {escape(t)}</th>" for n, t in TITLES.items())
    body, details = "", ""
    counts = " · ".join(f"{n} {escape(shown)}" for shown, n in
                        Counter(r.shown for _, _, checks in results for r in checks).most_common())
    for report, last_year, checks in results:
        f = report.filing
        cells = "".join(f'<td><a href="#{f.ticker}-{r.number}" style="color:{COLORS[r.label]};font-weight:600">'
                        f'{r.shown}</a><br><span class="src">{escape(r.summary)}</span></td>' for r in checks)
        body += f"<tr><td><strong>{f.ticker}</strong><br><span class='src'>{escape(f.company)}</span></td>{cells}</tr>"
        details += (f'<section><h2>{escape(f.company)} ({f.ticker})</h2><p><a href="{f.doc_url}" target="_blank" '
                    f'rel="noopener">10-K for {f.period}</a>' + (f' · <a href="{last_year.filing.doc_url}" target="_blank" '
                    f'rel="noopener">10-K for {last_year.filing.period}</a>' if last_year else "") + "</p>")
        for r in checks:
            rows = "".join(_test(t, report, last_year) for t in sorted(r.tests, key=lambda t: t.label == PASS))
            opened = " open" if r.label not in (PASS, CANT) else ""
            details += (f'<details id="{f.ticker}-{r.number}"{opened}><summary><strong>{r.number}. {escape(TITLES[r.number])}'
                        f'</strong>: {r.shown}. {escape(r.summary)}</summary><table>{rows}</table></details>')
        details += "</section>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AI Auditor: five checks</title>
<style>{CSS}details{{margin-top:12px}}summary{{cursor:pointer}}td{{font-size:14px}}</style></head><body><main>
<h1>Five checks, {len(results)} companies</h1><p>Every number links to its filing. Not an audit opinion or investment advice.</p><p><strong>{counts}</strong></p>
<section><table><thead><tr><th>Company</th>{head}</tr></thead><tbody>{body}</tbody></table></section>{details}</main></body></html>"""


def main(tickers: list[str]) -> int:
    edgar, results = Edgar(offline=True), []
    for ticker in tickers or COMPANIES:
        try:
            results.append(audit(edgar, ticker))
        except EdgarError as e:
            print(f"{ticker}: {e}")
            continue
        report, _, checks = results[-1]
        print(f"{ticker:5} {report.filing.period}  " + " | ".join(f"{r.number} {r.shown}" for r in checks))
        for r in checks:
            for (label, note), n in Counter((t.shown, t.note) for t in r.tests if t.label != PASS).items():
                print(f"        {r.number}: {label} x{n}: {note[:150]}")
    for shown, n in Counter(r.shown for _, _, checks in results for r in checks).most_common():
        print(f"{n:4}  {shown}")
    out = ROOT / "reports" / "phase2.html"
    out.write_text(page(results), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
