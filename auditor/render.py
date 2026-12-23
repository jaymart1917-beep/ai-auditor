"""Writes the statements to a single HTML page where every number opens its source."""
from __future__ import annotations

from decimal import Decimal
from html import escape

from .statements import NAMES, Report, Row, Statement

CSS = """
:root{--ink:#1d2430;--soft:#667085;--line:#e4e7ec;--bg:#f7f8fa;--card:#fff;--link:#1f5fbf}
@media(prefers-color-scheme:dark){:root{--ink:#e6e9ef;--soft:#98a2b3;--line:#2b3240;--bg:#12161d;--card:#1a1f29;--link:#8ab4f8}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:1080px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:0}
p{margin:4px 0;color:var(--soft)}a{color:var(--link);text-decoration:none}a:hover,a:focus{text-decoration:underline}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;margin-top:24px;padding:20px;overflow-x:auto}
table{border-collapse:collapse;width:100%;margin-top:12px}
th,td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--soft);font-weight:600;font-size:13px}
.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
.n a{color:inherit}.n a:hover,.n a:focus{color:var(--link)}
.h td{font-weight:600}.src{font-size:12px;color:var(--soft);word-break:break-word;max-width:260px}
"""


def scale(st: Statement) -> tuple[int, str]:
    values = [f for r in st.rows for f in r.cells if f and f.unit == "USD"]
    exps = [-int(f.decimals) for f in values if f.decimals not in (None, "INF")]
    common = max(set(exps), key=exps.count) if exps else 0
    if common >= 6:
        return 6, "USD in millions, except per-share amounts"
    if common >= 3:
        return 3, "USD in thousands, except per-share amounts"
    return 0, "USD"


def number(value: Decimal, unit: str, exp: int) -> str:
    if unit in ("USD", "shares"):
        value = value.scaleb(-exp)
    # normalize() drops trailing zeros so amounts are never rounded, only shortened
    text = f"{abs(value).normalize():,f}"
    if "/" in unit:
        text = f"{abs(value):,.2f}" if abs(value) == abs(value).quantize(Decimal("0.01")) else text
    return f"({text})" if value < 0 else text


def _row(row: Row, exp: int, doc_url: str) -> str:
    cells = []
    for i, fact in enumerate(row.cells):
        if fact is None:
            cells.append('<td class="n"></td>')
            continue
        url = doc_url + (f"#{fact.fact_id}" if fact.fact_id else "")
        cells.append(f'<td class="n"><a href="{escape(url)}" target="_blank" rel="noopener" '
                     f'title="Open this number in the filing">{number(row.shown(i), fact.unit, exp)}</a></td>')
    first = next((f for f in row.cells if f), None)
    source = ""
    if first:
        url = doc_url + (f"#{first.fact_id}" if first.fact_id else "")
        source = (f'<a href="{escape(url)}" target="_blank" rel="noopener">Filing</a> · '
                  f'{escape(row.concept.replace("_", ":", 1))}')
    return (f'<tr{" class=h" if row.is_heading else ""}><td style="padding-left:{8 + 14 * row.depth}px">'
            f'{escape(row.label)}</td>{"".join(cells)}<td class="src">{source}</td></tr>')


def _section(st: Statement, doc_url: str) -> str:
    exp, unit = scale(st)
    head = "".join(f'<th class="n">{c.end:%b %d, %Y}</th>' for c in st.columns)
    view = (f' · <a href="{escape(st.sec_view)}" target="_blank" rel="noopener">SEC\'s own view</a>'
            if st.sec_view else "")
    body = "\n".join(_row(r, exp, doc_url) for r in st.rows)
    return (f'<section><h2>{NAMES[st.kind]}</h2><p>{escape(st.title)} · {unit}{view}</p>'
            f'<table><thead><tr><th>Line item</th>{head}<th>Source and tag</th></tr></thead>'
            f'<tbody>{body}</tbody></table></section>')


def page(report: Report) -> str:
    f = report.filing
    missing = [NAMES[k] for k in NAMES if k not in {s.kind for s in report.statements}]
    note = f"<p><strong>Couldn't find: {', '.join(missing)}</strong></p>" if missing else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(f.company)} {f.form}</title>
<style>{CSS}</style></head><body><main>
<h1>{escape(f.company)} ({escape(f.ticker)})</h1>
<p>{f.form} for the year ended {f.period}, filed {f.filed} ·
<a href="{escape(f.doc_url)}" target="_blank" rel="noopener">Full filing</a> ·
<a href="{escape(f.index_url)}" target="_blank" rel="noopener">Filing index</a></p>
<p>Click any number to open it in the filing. A blank means the filing gives no number there.</p>{note}
{"".join(_section(s, f.doc_url) for s in report.statements)}
<p style="margin-top:24px">Not an audit opinion or investment advice.</p>
</main></body></html>"""
