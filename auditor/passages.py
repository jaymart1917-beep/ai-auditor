"""Finds exact passages in a filing. A quote is only ever text copied from the filing itself."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import wraps
from urllib.parse import quote

from lxml import html

from .statements import Report

# The sentence must be about how earlier figures are presented, not any use of the word "reclassified".
PRIOR = re.compile(r"(?i)\b(prior|previous|previously|comparative)\b")
CHANGED = re.compile(r"(?i)\b(re-?classified|recast|(?<!amended and )(?<!amended & )restated)\b|\breclassifications? (have|has) been made\b|\bnow (presented|included|reported)\b|\bconform(ed)?\b[^.]{0,30}\b(current|presentation)")
UNRELATED = re.compile(r"(?i)\bsegments?\b|other comprehensive|\bLevel [123]\b|material weakness|internal control")
# "Restated" can be the name of a legal paper, and a sentence can say that figures were not changed.
NOT_FIGURES = re.compile(r"(?i)\brestated (articles|certificate|bylaws|by-laws|charter|\w+ agreement|agreement|plan)\b|\bnot (been )?(restated|recast|reclassified)\b"
                         r"|\bretrospective review\b|\bexchange rates?\b")
SALE = re.compile(r"(?i)\breclassified\b[^.]{0,160}\b(to|as) ((non)?current )?(assets )?held for sale\b")
STATEMENT = {"balance": r"balance sheets?|statements? of financial (condition|position)",
             "income": r"(income statements?|statements? of (\w+ ){0,2}(operations|income|loss|earnings))",
             "cashflow": r"(cash flow statements?|statements? of cash flows?)"}
# Earlier figures were changed on purpose. Rules for future filings and the filing's cover page don't count.
RESTATED = re.compile(r"(?i)(?<!amended and )\b(restated|recast|revised|retrospectively|retroactively|retrospective)\b")
# An error in earlier figures that was fixed. The figures changed, whatever name the filing gives it.
CORRECTED = re.compile(r"(?i)\b(corrected|corrects|correction of)\b[^.]{0,60}\b(errors?|misstatements?)\b|\b(errors?|misstatements?)\b[^.]{0,80}\b(been|were|was) corrected\b")
YEARLY = re.compile(r"(?i)\brestatement of\b[^.]{0,120}\b(annual report|10-K\b|annual financial statements|years? ended)")
STOPPED = re.compile(r"(?i)\bdiscontinued operations?\b")
EVERY = re.compile(r"(?i)\b(all|prior|previous|comparative|earlier) (\w+ )?(periods?|years?)\b|\bpreviously (issued|reported)\b")
NOT_DONE = re.compile(r"(?i)\b(may|might|could|should|would|will|permitted|requires?|required|modified|if|early adoption)\b"
                      r"|check mark|effective for|certificate|stock split|recovery analysis|not (been )?restated")
PAPERS = re.compile(r"(?i)\bagreement|\bby-?laws\b|\bquarter|\b(three|six|nine) months\b|\b10-Q\b")  # not about a past year
OWN = re.compile(r"(?i)\b(have|has) restated (our|its|the) (\w+ ){0,3}financial statements\b")
NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                      "fifteen sixteen seventeen eighteen nineteen twenty".split(), 1)}
NUMBERS |= {"twenty-five": 25, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy-five": 75, "one hundred": 100}
BLOCKS = {"p", "div", "td", "li"}


@dataclass(frozen=True)
class Passage:
    text: str
    url: str


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def blocks(document: bytes) -> list[str]:
    out = []
    root = html.fromstring(document)
    for hidden in root.xpath('//*[local-name()="ix:header" or local-name()="header"]'):
        hidden.drop_tree()  # machine-readable data a reader never sees, so it can't be quoted
    for el in root.iter("p", "div", "li"):
        if not any(isinstance(c.tag, str) and c.tag in BLOCKS | {"table"} for c in el.iterdescendants()):
            text = squash(el.text_content())
            if len(text) > 40:
                out.append(text)
    return out


def sentences(report: Report) -> list[tuple[str, str]]:
    """(document, sentence) pairs, read once per filing because large filings take seconds to parse."""
    if report.package.sentences is None:
        report.package.sentences = list(_sentences(report))
    return report.package.sentences


def _sentences(report: Report):
    seen = set()
    for name, body in report.package.documents.items():
        for block in blocks(body):
            for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block):
                if sentence not in seen:
                    seen.add(sentence)
                    yield name, sentence


def once(search):
    """The sentences of a filing don't change, so each search is made once. The answer is copied, because callers cut and sort it."""
    @wraps(search)
    def saved(report: Report, *how):
        years = tuple(c.end.year for st in report.statements for c in st.columns)
        found = report.package.__dict__.setdefault("found", {})
        key = (search.__name__, years, *how)
        if key not in found:
            found[key] = search(report, *how)
        return found[key].copy()
    return saved


def _find(report: Report, wanted) -> list[Passage]:
    return [Passage(text, f"{report.filing.base_url}{name}#:~:text={quote(' '.join(text.split()[:8]), safe='')}")
            for name, text in sentences(report) if wanted(text)]


def _earlier(report: Report, text: str) -> bool:
    """The sentence is about earlier figures: it says so, or it names an earlier year and what was changed."""
    years = {str(c.end.year) for st in report.statements for c in st.columns[1:]}
    return bool(PRIOR.search(text) or EVERY.search(text) or OWN.search(text)) or (any(y in text for y in years) and bool(
        re.search(r"(?i)\bamounts? in the 20\d\d\b|\b20\d\d (periods?|amounts|figures|financial statements)\b|" + "|".join(STATEMENT.values()), text)))


@once
def reasons(report: Report, held_for_sale: bool = False) -> list[Passage]:
    """Sentences that say earlier figures were rearranged, or that something was moved to held for sale."""
    return _find(report, lambda s: (_earlier(report, s) and CHANGED.search(s) and not UNRELATED.search(s) and not NOT_FIGURES.search(s))
                 or (held_for_sale and SALE.search(s)))


def _corrected(report: Report, text: str) -> bool:
    """The filing says it corrected errors in, or restated, the figures of an earlier year that it shows."""
    years = {str(c.end.year) for st in report.statements for c in st.columns[1:]}
    if not (EVERY.search(text) or any(y in text for y in years)) or re.search(r"(?i)\b(may|might|could|should|would|will|if)\b|check mark|\bnot (been )?(corrected|restated)", text):
        return False
    return bool(YEARLY.search(text) or (CORRECTED.search(text) and re.search(r"(?i)financial statements|" + "|".join(STATEMENT.values()), text)
                                        and not re.search(r"(?i)\bquarter|\b(three|six|nine) months\b|\b10-Q\b", text)))


@once
def restatements(report: Report, kind: str, same_income: bool) -> list[Passage]:
    """Sentences that say earlier figures were restated or moved to discontinued operations. A sentence that only says
    amounts on this statement were reclassified counts while net income is unchanged, because that can't change it."""
    def wanted(s):
        if _corrected(report, s):
            return True
        if UNRELATED.search(s) or NOT_FIGURES.search(s) or NOT_DONE.search(s) or PAPERS.search(s) or not _earlier(report, s):
            return False
        moved = re.search(r"(?i)\breclassified\b", s) and not re.search(r"(?i)\b(restated|recast|retrospectively)\b", s)
        if moved:
            return same_income and bool(re.search("(?i)" + STATEMENT[kind], s))
        return bool(RESTATED.search(s) or (STOPPED.search(s) and EVERY.search(s)))
    return _find(report, wanted)


@once
def split_ratios(report: Report) -> set[int]:
    """Split ratios stated in words or digits, e.g. 1-for-10 or one-for-twenty."""
    number = r"(\d+|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"
    out = set()
    for _, text in sentences(report):
        if re.search(r"(?i)\b(stock|share) (split|consolidation)\b", text):
            for pair in re.findall(rf"(?i)\b{number}\)?[- ]?(?:\(\d+\))?[- ]?for[- ]{number}\b", text):
                a, b = (int(x) if x.isdigit() else NUMBERS[x.lower()] for x in pair)
                if min(a, b) == 1 and max(a, b) > 1:
                    out.add(max(a, b))
    return out


@once
def share_restatement(report: Report) -> list[Passage]:
    """Sentences that say earlier weighted average share counts were restated."""
    return _find(report, lambda s: re.search(r"(?i)\bweighted[- ]average\b", s) and re.search(r"(?i)\bshares\b", s)
                 and RESTATED.search(s) and not NOT_DONE.search(s))


@once
def cash_in_sale(report: Report) -> list[Passage]:
    """Sentences that say cash includes or excludes cash held in a business for sale."""
    return _find(report, lambda s: re.search(r"(?i)\bcash and cash equivalents\b|\brestricted cash\b", s)
                 and re.search(r"(?i)\bheld for sale\b|\bdisposal groups?\b|\bdiscontinued operations\b", s)
                 and re.search(r"(?i)\b(includ|exclud)", s))


@once
def stock_dividend(report: Report) -> list[Passage]:
    """Sentences that say earlier share or per-share figures were restated for a dividend paid in shares."""
    return _find(report, lambda s: re.search(r"(?i)\b(stock|share) dividends?\b", s)
                 and re.search(r"(?i)\b(retroactive(ly)?|retrospective(ly)?|restated|recast)\b", s)
                 and re.search(r"(?i)\bper[- ]share\b|\bshares\b", s)
                 and not re.search(r"(?i)\b(may|might|could|should|would|will|if|warrants?|plan|awards?)\b|\bnot been\b", s))


@once
def stock_dividend_rates(report: Report) -> set[str]:
    """Rates such as the 5 in "a 5% stock dividend"."""
    return {m for _, s in sentences(report) for m in re.findall(r"(?i)\b(\d{1,2}(?:\.\d+)?)% (?:stock|share) dividend", s) if 0 < float(m) < 100}


@once
def stock_split(report: Report) -> list[Passage]:
    """Sentences that say earlier per-share figures were restated for a stock split."""
    return _find(report, lambda s: re.search(r"(?i)\b(stock|share) (split|consolidation)\b", s)
                 and re.search(r"(?i)\b(retroactive|restated|adjusted|recast)", s))


def rank(found: list[Passage], label: str) -> list[Passage]:
    """Sentences naming the changed line first, then those about the statements and how they are presented, then other earlier figures."""
    key = re.sub(r"\W+", " ", label).strip().lower()
    about = re.compile(r"(?i)\bpresentation\b|\bfinancial statements\b|\bperiods presented\b|\bconform|" + "|".join(STATEMENT.values()))
    return sorted(found, key=lambda p: (key not in re.sub(r"\W+", " ", p.text).lower(), not about.search(p.text), not PRIOR.search(p.text)))
