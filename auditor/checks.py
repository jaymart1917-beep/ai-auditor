"""The five checks. All arithmetic is exact, and a missing number is never replaced with a guess."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import passages
from .statements import NAMES, Report, Statement
from .xbrl import Context, Fact, best_fact, parse_calculations

PASS, EXPLAINED, REVIEW, CANT = "Pass", "Explained", "Needs review", "Couldn't check"
MATH_ONLY = "Math only, no note found"
TITLES = {
    1: "Assets = liabilities + equity",
    2: "Subtotals add up",
    3: "Net income matches across statements",
    4: "Ending cash ties to the balance sheet",
    5: "Last year's numbers match last year's filing",
}
EQUITY = {"us-gaap_StockholdersEquity", "us-gaap_MinorityInterest", "us-gaap_PartnersCapital",
          "us-gaap_StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
          "us-gaap_PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest"}
TEMPORARY_EQUITY = re.compile(r"TemporaryEquity|RedeemableNoncontrollingInterest")
NET_INCOME = ["us-gaap_ProfitLoss", "us-gaap_NetIncomeLoss",
              "us-gaap_IncomeLossFromContinuingOperationsIncludingPortionAttributableToNoncontrollingInterest",
              "us-gaap_IncomeLossFromContinuingOperations", "us-gaap_NetIncomeLossAvailableToCommonStockholdersBasic"]
ENTITY_AXIS = re.compile(r"LegalEntityAxis|ConsolidatedEntitiesAxis")
NCI_INCOME = re.compile(r"us-gaap_(NetIncomeLossAttributableTo\w*Noncontrolling\w*|MinorityInterestIn\w+)")


@dataclass
class Term:
    label: str
    fact: Fact
    weight: Decimal = Decimal(1)


@dataclass
class Test:
    """One comparison: a printed number against the numbers that should equal it."""
    name: str
    label: str
    note: str = ""
    period: Context | None = None
    printed: Term | None = None
    parts: list[Term] = field(default_factory=list)
    difference: Decimal | None = None
    evidence: list = field(default_factory=list)
    essential: bool = False  # the check can't pass if this comparison couldn't be made

    @property
    def shown(self) -> str:
        """The label a reader sees. An explanation without a quote from the filing says so."""
        return f"{EXPLAINED}: {MATH_ONLY}" if self.label == EXPLAINED and not self.evidence else self.label


@dataclass
class Result:
    number: int
    label: str
    summary: str
    tests: list[Test] = field(default_factory=list)

    @property
    def shown(self) -> str:
        """Counts as backed by a quote only if every explained comparison in it is."""
        weak = next((t.shown for t in self.tests if t.shown != t.label), None)
        return weak if weak and self.label == EXPLAINED else self.label


def rounding(fact: Fact) -> Decimal:
    """The most a printed number can differ from the exact one: half of its last printed digit."""
    if fact.decimals in (None, "INF"):
        return Decimal(0)
    return Decimal(10) ** -int(fact.decimals) / 2


def compare(name: str, printed: Term, parts: list[Term]) -> Test:
    total = sum((t.weight * t.fact.value for t in parts), Decimal(0))
    allowed = rounding(printed.fact) + sum((abs(t.weight) * rounding(t.fact) for t in parts), Decimal(0))
    difference = printed.fact.value - total
    ok = abs(difference) <= allowed
    note = "" if difference == 0 else "Within rounding" if ok else "Doesn't match"
    return Test(name, PASS if ok else REVIEW, note, printed.fact.context, printed, parts, difference)


def overall(number: int, tests: list[Test], nothing: str) -> Result:
    count = {k: sum(t.label == k for t in tests) for k in (PASS, EXPLAINED, REVIEW, CANT)}
    done = len(tests) - count[CANT]
    if not done:
        return Result(number, CANT, tests[0].note if tests else nothing, tests)
    blocked = next((t for t in tests if t.essential and t.label == CANT), None)
    if blocked and not count[REVIEW]:
        return Result(number, CANT, blocked.note, tests)
    label = REVIEW if count[REVIEW] else EXPLAINED if count[EXPLAINED] else PASS
    summary = f"{count[PASS]} of {done} comparisons match"
    if count[CANT]:
        summary += f"; {count[CANT]} couldn't be checked"
    return Result(number, label, summary, tests)


class Auditor:
    def __init__(self, report: Report, last_year: Report | None = None):
        self.report, self.last_year = report, last_year
        self.st: dict[str, Statement] = {s.kind: s for s in report.statements}
        self.facts = report.package.facts
        self.rules = parse_calculations(report.package.calculations)

    def run(self) -> list[Result]:
        return [self.balance(), self.subtotals(), self.net_income(), self.cash(), self.prior_year()]

    # --- helpers ---
    def _term(self, st: Statement, concept: str, column: int, weight=Decimal(1)) -> Term | None:
        # A balance on the cash flow statement is printed as opening and closing; rules are about the closing one.
        fact = st.find(concept, column, closing=True)
        if fact is None:
            found = self.facts.get((concept, st.columns[column]))
            fact = best_fact(found) if found else None
        return Term(st.label(concept), fact, weight) if fact else None

    def _terms(self, st: Statement, concept: str, column: int, weight=Decimal(1)) -> list[Term]:
        """A part of a total. If only its breakdown is printed (e.g. product and service), use every piece."""
        whole = self._term(st, concept, column, weight)
        if whole:
            return [whole]
        pieces: dict[str, list[Term]] = {}
        for r in st.rows:
            if r.concept == concept and len(r.dims) == 1 and r.cells[column] and not ENTITY_AXIS.search(r.dims[0][0]):
                pieces.setdefault(r.dims[0][0], []).append(Term(r.label, r.cells[column], weight))
        return next(iter(pieces.values())) if len(pieces) == 1 else []

    def _rules_for(self, st: Statement) -> list[tuple[str, list[tuple[str, Decimal]]]]:
        """Subtotal rules for a statement. Another section's rule is used only when this one has none for that total,
        because a note may split the same total in a different way."""
        own = self.rules.get(st.role, {})
        printed = {r.concept for r in st.rows if not r.is_heading}
        found, seen = [], set()
        for role in sorted(self.rules, key=lambda uri: uri != st.role):
            for total, parts in self.rules[role].items():
                key = (total, frozenset(parts))
                if key in seen or total not in printed:
                    continue
                if role == st.role or (total not in own and all(c in printed for c, _ in parts)):
                    seen.add(key)
                    found.append((total, parts))
        return found

    def _missing(self, kind: str, number: int) -> Result:
        return Result(number, CANT, f"{NAMES[kind]} not found in the tagged data")

    # --- check 1 ---
    def balance(self) -> Result:
        st = self.st.get("balance")
        if not st:
            return self._missing("balance", 1)
        both = "us-gaap_LiabilitiesAndStockholdersEquity"
        rule = next((parts for total, parts in self._rules_for(st) if total == both), None)
        if rule is None:
            printed = {r.concept for r in st.rows if not r.is_heading}
            equity = max(printed & EQUITY, key=len, default=None)  # the longer name includes noncontrolling interests
            pieces = [c for c in printed if c == "us-gaap_Liabilities" or TEMPORARY_EQUITY.search(c)] + [equity]
            if equity == "us-gaap_StockholdersEquity" and "us-gaap_MinorityInterest" in printed:
                pieces.append("us-gaap_MinorityInterest")
            if equity and "us-gaap_Liabilities" in printed:
                rule = [(c, Decimal(1)) for c in pieces]
        tests = []
        for i, column in enumerate(st.columns):
            assets, total = self._term(st, "us-gaap_Assets", i), self._term(st, both, i)
            if assets and total:
                tests.append(compare("Total assets = total liabilities and equity", assets, [total]))
            name = "Total assets = liabilities + equity, from their parts"
            parts = [t for c, w in rule or [] for t in self._terms(st, c, i, w)]
            if not assets or not any(t.fact.concept in EQUITY for t in parts):
                tests.append(Test(name, CANT, "Liabilities and equity aren't both available", column, essential=True))
                continue
            test = compare(name, assets, parts)
            liabilities = [t for t in parts if t.fact.concept not in EQUITY
                           and not TEMPORARY_EQUITY.search(t.fact.concept)]
            if all(t.fact.concept != "us-gaap_Liabilities" for t in liabilities):
                value = sum(t.weight * t.fact.value for t in liabilities)
                test.note = (test.note + ". " if test.note else "") + (
                    f"Total liabilities isn't reported, so it was calculated: "
                    f"{' + '.join(money(t.fact.value) for t in liabilities)} = {money(value)}")
            tests.append(test)
        return overall(1, tests, "No balance sheet columns found")

    # --- check 2 ---
    def subtotals(self) -> Result:
        tests = []
        for kind, st in self.st.items():
            rules = self._rules_for(st)
            for total, parts in rules:
                found = []
                for i, column in enumerate(st.columns):
                    printed = self._term(st, total, i)
                    if printed is None:
                        continue
                    terms = [(c, self._terms(st, c, i, w)) for c, w in parts]
                    present = [t for _, group in terms for t in group]
                    name = f"{NAMES[kind]}: {printed.label}"
                    if not present:
                        tests.append(Test(name, CANT, "None of its parts are reported", column))
                        continue
                    # A line left blank this year but filled in others is printed as "none", not missing.
                    absent = {c for c, group in terms if not group
                              and not any(r.concept == c and any(r.cells) for r in st.rows)}
                    found.append((compare(name, printed, present), absent))
                # A missing part excuses a mismatch only if the total never adds up without it. If it does add up
                # in another year, the part isn't needed and the mismatch is real.
                unneeded = [absent for test, absent in found if test.label == PASS]
                for test, absent in found:
                    if test.label == REVIEW and absent and not any(absent <= other for other in unneeded):
                        test.label = CANT
                        test.note = f"No number is reported for: {', '.join(sorted(st.label(c) for c in absent))}"
                    tests.append(test)
            covered = {total for total, _ in rules}
            for row in st.rows:
                if row.is_total and not row.is_heading and row.concept not in covered:
                    tests.append(Test(f"{NAMES[kind]}: {row.label}", CANT,
                                      "The company's data doesn't say which lines add up to this total"))
            tests += self._breakdowns(kind, st)
        return overall(2, tests, "The filing has no subtotal rules")

    def _breakdowns(self, kind: str, st: Statement) -> list[Test]:
        """Lines split on the statement itself, e.g. product + service revenue = total revenue."""
        groups: dict = {}
        for row in st.rows:
            if len(row.dims) == 1:
                groups.setdefault((row.concept, row.dims[0][0]), []).append(row)
        tests = []
        for (concept, _), rows in groups.items():
            if len(rows) < 2:
                continue
            found = []
            for i in range(len(st.columns)):
                printed = self._term(st, concept, i)
                parts = [Term(r.label, r.cells[i]) for r in rows if r.cells[i]]
                if printed and len(parts) == len(rows):
                    found.append(compare(f"{NAMES[kind]}: {printed.label}, by part", printed, parts))
            # If it never adds up, the parts shown aren't a full breakdown, so there is nothing to test.
            if any(t.label == PASS for t in found):
                tests += found
        return tests

    # --- check 3 ---
    def net_income(self) -> Result:
        income, flow = self.st.get("income"), self.st.get("cashflow")
        if not income or not flow:
            return self._missing("cashflow" if income else "income", 3)
        tests = []
        for i, column in enumerate(flow.columns):
            name = "Net income: cash flow statement = income statement"
            start = next((c for c in NET_INCOME if flow.find(c, i)), None)
            if column not in income.columns or start is None:
                tests.append(Test(name, CANT, "No matching net income line on both statements", column))
                continue
            j = income.columns.index(column)
            printed = Term(flow.label(start) + " (cash flow)", flow.find(start, i))
            same = income.find(start, j)
            if same:
                tests.append(compare(name, printed, [Term(income.label(start), same)]))
                continue
            parent = income.find("us-gaap_NetIncomeLoss", j)
            outside = [Term(r.label, r.cells[j]) for r in income.rows if NCI_INCOME.fullmatch(r.concept) and r.cells[j]]
            if start == "us-gaap_ProfitLoss" and parent:
                test = compare(name, printed, [Term(income.label(parent.concept), parent), *outside])
                test.note = (test.note + ". " if test.note else "") + "Includes noncontrolling interests"
                tests.append(test)
            else:
                tests.append(Test(name, CANT, "The two statements use different measures of net income", column))
        return overall(3, tests, "No annual columns found")

    # --- check 4 ---
    def cash(self) -> Result:
        sheet, flow = self.st.get("balance"), self.st.get("cashflow")
        if not sheet or not flow:
            return self._missing("cashflow" if sheet else "balance", 4)
        ending = next((r.concept for r in reversed(flow.rows) if not r.dims and any(r.cells)
                       and re.match(r"us-gaap_Cash\w*$", r.concept) and "PeriodIncrease" not in r.concept
                       and sum(x.concept == r.concept for x in flow.rows) > 1), None)
        if ending is None:
            return Result(4, CANT, "No opening and closing cash lines found on the cash flow statement")
        tests = []
        for i, column in enumerate(flow.columns):
            close = flow.find(ending, i, closing=True)
            opening = flow.find(ending, i)
            # Companies with businesses held for sale print two "change" lines; the last leads to closing cash.
            change = next((r.cells[i] for r in reversed(flow.rows)
                           if "PeriodIncreaseDecrease" in r.concept and r.cells[i]), None)
            if close and opening and change and opening is not close:
                tests.append(compare("Opening cash + change = closing cash", Term("Closing cash", close),
                                     [Term("Opening cash", opening), Term("Change in cash", change)]))
            j = next((k for k, c in enumerate(sheet.columns) if c.end == column.end), None)
            if j is not None:
                tests.append(self._tie_cash(sheet, j, flow, ending, close))
        return overall(4, tests, "No year appears on both statements")

    def _tie_cash(self, sheet, j, flow, ending, close) -> Test:
        name = "Closing cash = cash on the balance sheet"
        column = sheet.columns[j]
        if close is None:
            return Test(name, CANT, "No closing cash for this year", column)
        printed = Term("Closing cash (cash flow)", close)
        lines = [Term(r.label, r.cells[j]) for r in sheet.rows if r.cells[j] and not r.dims and not r.is_total
                 and re.match(r"us-gaap_(Cash(?!CashEquivalentsAndShortTerm)\w*|RestrictedCash\w*"
                              r"|InterestBearingDepositsInBanks)$", r.concept)]
        if not lines:
            return Test(name, CANT, "No cash line on the balance sheet", column)
        first = compare(name, printed, lines[:1])
        if first.label == PASS:
            return first
        # The company's own reconciliation, wherever it appears in the filing.
        for rules in self.rules.values():
            parts = [t for c, w in rules.get(ending, []) if (t := self._term(sheet, c, j, w))]
            if len(parts) > 1 and len(parts) == len(rules[ending]) and parts[0].fact.concept.startswith("us-gaap_Cash"):
                test = compare(name, printed, parts)
                if test.label == PASS:
                    test.note = "Matches using the company's own reconciliation, which includes restricted cash"
                    return test
        for n in range(2, len(lines) + 1):
            test = compare(name, printed, lines[:n])
            if test.label == PASS:
                test.note = "Matches after adding the balance sheet's other cash lines"
                return test
        restricted = {}
        for (concept, ctx), found in self.facts.items():
            if ctx == column and re.search(r"RestrictedCash", concept) and concept != ending:
                restricted[concept] = Term(concept.split("_", 1)[1], best_fact(found))
        later = [t for c, t in restricted.items() if c.endswith("Noncurrent")]
        now = [t for c, t in restricted.items() if not c.endswith("Noncurrent")]
        for extra in [*([t] for t in restricted.values()), *([a, b] for a in now for b in later)]:
            test = compare(name, printed, [lines[0], *extra])
            if test.label == PASS:
                test.note = "Matches after adding restricted cash reported in the notes"
                return test
        held = self._cash_held_for_sale(column, name, printed, lines[0], now, later)
        if held:
            return held
        if not restricted:
            first.label, first.essential = CANT, True
            first.note = (f"The two differ by {money(first.difference)}, and the filing has no tagged "
                          "restricted cash amount to explain it")
        return first

    def _cash_held_for_sale(self, column, name, printed, line, now, later) -> Test | None:
        """Closing cash can include cash inside a business held for sale, which the balance sheet shows elsewhere.
        Accepted only if the company reports its cash total without that business and the balance sheet ties to it."""
        for (concept, ctx), found in self.facts.items():
            if ctx != column or not re.search(r"Cash\w*Exclud\w*(HeldForSale|DisposalGroup)", concept):
                continue
            without = Term("Closing cash excluding businesses held for sale", best_fact(found))
            for extra in [[], *([t] for t in now + later), *([a, b] for a in now for b in later)]:
                extra = [t for t in extra if t.fact.concept != concept]
                test = compare(name, without, [line, *extra])
                if test.label == PASS:
                    gap = printed.fact.value - without.fact.value
                    test.label = EXPLAINED
                    test.evidence = passages.cash_in_sale(self.report)[:2]
                    test.note = (f"The cash flow statement's {money(printed.fact.value)} includes {money(gap)} held in "
                                 f"businesses for sale. The company's own total without it, "
                                 f"{money(without.fact.value)}, ties to the balance sheet")
                    return test
        return None

    # --- check 5 ---
    def prior_year(self) -> Result:
        if self.last_year is None:
            return Result(5, CANT, "Last year's 10-K isn't available")
        old = {s.kind: s for s in self.last_year.statements}
        tests: list[Test] = []
        for kind, st in self.st.items():
            before = old.get(kind)
            for i, column in enumerate(st.columns):
                if before and column in before.columns:
                    tests += self._compare_years(st, i, before, before.columns.index(column))
        self._stock_split([t for t in tests if t.label == REVIEW])
        return overall(5, tests, "No year appears in both filings")

    def _compare_years(self, st: Statement, i: int, before: Statement, j: int) -> list[Test]:
        old_facts = self.last_year.package.facts
        tests, matched = [], set()
        moves: dict[str, Decimal] = {}  # how much each line changed; a new line counts in full
        fresh: set[str] = set()  # lines printed in only one of the two filings
        same_line: dict[str, str] = {}

        def alike(rows, row, key):
            return [r for r in rows if key(r) == key(row)]

        for row in st.rows:
            now = row.cells[i]
            if now is None:
                continue
            name = f"{NAMES[st.kind]}: {row.label}"
            by_tag, by_label = (lambda r: (r.concept, r.dims)), (lambda r: (words(r.label), len(r.dims)))
            twin, flip = None, Decimal(1)
            for key in (by_tag, by_label):  # a company may change a line's tag but keep its wording
                here = alike(st.rows, row, key)
                there = [r for r in alike(before.rows, row, key) if r.cells[j] and r.cells[j].unit == now.unit]
                if there and (len(here) == len(there) or key is by_tag):
                    twin = there[min(here.index(row), len(there) - 1)]
                    if key is by_label and id(twin) in matched:
                        twin = None
                        continue
                    flip = Decimal(-1) if key is by_label and twin.negate != row.negate else flip
                    break
            weightless = bool(row.dims) and st.find(row.concept, i) is not None  # already counted in its total
            if twin:
                matched.add(id(twin))
                same_line[twin.concept] = row.concept
                test = compare(name, Term(row.label, now), [Term("Last year's filing", twin.cells[j], flip)])
                delta = test.difference
            else:
                delta = now.value
                fresh.add(row.concept)
                noted = old_facts.get((row.concept, now.context))
                if noted:
                    test = compare(name, Term(row.label, now), [Term("Last year's filing", best_fact(noted))])
                    test.note = (test.note + ". " if test.note else "") + "New line; last year's figure is from its notes"
                else:
                    test = Test(name, CANT, "New line: last year's filing doesn't show it", st.columns[i], Term(row.label, now))
            if not weightless:
                moves[row.concept] = moves.get(row.concept, Decimal(0)) + delta
            tests.append(test)
        for r in before.rows:
            if r.cells[j] and id(r) not in matched and not (r.dims and before.find(r.concept, j)):
                moves[r.concept] = moves.get(r.concept, Decimal(0)) - r.cells[j].value
                fresh.add(r.concept)
        self._explain(st, before, tests, moves, fresh, same_line)
        return tests

    def _explain(self, st, before, tests, moves, fresh, same_line) -> None:
        """Explain a changed line only if every dollar is accounted for by other lines and the top total didn't move."""
        changed = [t for t in tests if t.label == REVIEW and t.printed.fact.unit == "USD"]
        if not changed:
            return
        old_rules: dict[str, list] = {}
        for total, parts in Auditor(self.last_year)._rules_for(before):
            old_rules.setdefault(same_line.get(total, total), []).extend(parts)
        rules = {}
        for total, parts in self._rules_for(st):
            gone = [(c, w) for c, w in old_rules.get(total, []) if c in fresh and c not in dict(parts)]
            rules[total] = parts + gone
        unit = max(rounding(t.printed.fact) for t in changed) * 2

        def balanced(total):
            movers = [w * moves.get(c, 0) for c, w in rules[total]]
            return any(movers) and abs(sum(movers) - moves.get(total, 0)) <= unit

        def settled(total, seen=()):
            if not moves.get(total, 0):
                return total
            for above, parts in rules.items():
                if above not in seen and total in dict(parts) and balanced(above):
                    top = settled(above, (*seen, total))
                    if top:
                        return top
            return None

        quotes = None
        for t in changed:
            concept = t.printed.fact.concept
            home = next((x for x, parts in rules.items() if concept in dict(parts) and balanced(x) and settled(x)), None)
            if home is None:
                continue
            movers = [c for c, _ in rules[home] if moves.get(c)]
            if quotes is None:
                sale = any(re.search(r"HeldForSale|DisposalGroup", c) for c in moves if moves[c])
                quotes = passages.reasons(self.report, held_for_sale=sale)
            t.evidence = passages.rank(quotes, t.printed.label)[:2]
            t.note = f"Amounts moved between lines; {st.label(settled(home))} is unchanged"
            if t.evidence:
                t.label = EXPLAINED
            elif any(c in fresh for c in movers):
                t.label = EXPLAINED
                t.note += ". A line was split or combined"
            else:
                t.note += ", but the filing gives no reason"

    def _stock_split(self, changed: list[Test]) -> None:
        ratios = {f.value for (c, _), fs in self.facts.items() if "StockSplitConversionRatio" in c for f in fs}
        for t in changed:
            now, was = t.printed.fact, t.parts[0].fact.value
            if now.unit in ("shares", "USD/shares") and now.value and was:
                ratio = now.value / was if now.unit == "shares" else was / now.value
                match = next((r for r in ratios if r > 1 and abs(ratio / r - 1) < Decimal("0.01")), None)
                if match:
                    t.label, t.note = EXPLAINED, f"Restated for a {match:f}-for-1 stock split tagged in this filing"
                    t.evidence = passages.stock_split(self.report)[:2]


def words(label: str) -> str:
    return re.sub(r"\W+", " ", re.sub(r"\d", "", label)).strip().lower()


def money(value: Decimal) -> str:
    """Amounts in millions when they are whole or large enough, otherwise in full."""
    if abs(value) >= 1_000_000 and value % 100_000 == 0:
        return f"{(value / 1_000_000).normalize():,f}M"
    return f"{value.normalize():,f}"
