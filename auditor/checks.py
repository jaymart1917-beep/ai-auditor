"""The five checks. All arithmetic is exact, and a missing number is never replaced with a guess."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from functools import lru_cache
from itertools import product

from . import passages
from .statements import NAMES, Report, Statement
from .xbrl import Context, Fact, best_fact, opening_context, parse_calculations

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
NCI_CONTINUING = "us-gaap_IncomeLossFromContinuingOperationsAttributableToNoncontrollingEntity"
OWNED_VIE = (("srt_ConsolidatedEntitiesAxis", "us-gaap_VariableInterestEntityPrimaryBeneficiaryMember"),)
CASH_LINE = re.compile(r"us-gaap_(Cash|RestrictedCash)")
AS_PRINTED = "Adds up as printed; a sign in the company's data is reversed"
HELD_CASH = re.compile(r"Cash(?!\w*PeriodIncrease)\w*(DisposalGroup|HeldForSale|DiscontinuedOperation)")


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
    in_step: bool = False  # the line and every total that uses it changed by amounts that agree with each other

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


def rounding_limit(each: list[Decimal]) -> Decimal:
    """The most that rounding can explain. For a few numbers that's the sum of what each can be off by. For many, the
    errors mostly cancel, so the limit is four standard deviations: rounding alone passes it about once in 16,000 times."""
    return min(sum(each, Decimal(0)), 4 * (sum((r * r for r in each), Decimal(0)) / 3).sqrt())


def compare(name: str, printed: Term, parts: list[Term]) -> Test:
    total = sum((t.weight * t.fact.value for t in parts), Decimal(0))
    allowed = rounding_limit([rounding(printed.fact), *(abs(t.weight) * rounding(t.fact) for t in parts)])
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
        self._sums: dict | None = None
        self._last: Auditor | None = None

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
        for dims, term in self._pieces(st, concept, column, weight).items():
            if len(dims) == 1 and not ENTITY_AXIS.search(dims[0][0]):
                pieces.setdefault(dims[0][0], []).append(term)
        return next(iter(pieces.values())) if len(pieces) == 1 else []

    def _pieces(self, st: Statement, concept: str, column: int, weight=Decimal(1)) -> dict[tuple, Term]:
        """Every printed piece of a line, each counted once even if the company lists the line twice."""
        return {r.dims: Term(r.label, r.cells[column], weight) for r in st.rows
                if r.concept == concept and r.dims and r.cells[column]}

    def _another_reading(self, st: Statement, name: str, printed: Term, parts, column: int, signs: bool) -> Test | None:
        """The company's rule can be right while the plain reading of it is wrong. Tries only what is printed on the
        statement: lines shown per entity, parts that aren't printed at all, and, if `signs`, the signs a reader sees."""
        rows = {r.concept: r for r in reversed(st.rows) if any(r.cells)}
        shown = [(c, w) for c, w in parts if c in rows]
        choices, split = [], 0
        for c, w in shown:
            whole = [t for t in [self._term(st, c, column, w)] if t]
            pieces = list(self._pieces(st, c, column, w).values())
            split += bool(pieces)
            owned = [t for dims, t in self._pieces(st, c, column, w).items() if dims == OWNED_VIE]
            choices.append([whole, whole + pieces, pieces, *([whole + owned] if owned and len(pieces) > 1 else [])]
                           if pieces and whole else [pieces, []] if pieces else [whole])
        if split:
            every = [min(k, len(group) - 1) for k in (1, 2) for group in choices]  # the same reading for every line first
            n = len(choices)
            tries = [[group[every[k * n + i]] for i, group in enumerate(choices)] for k in (0, 1)]
        else:
            tries = []
        for picks in (tries, product(*choices) if split <= 6 else []):
            for pick in picks:
                test = compare(name, printed, [t for group in pick for t in group])
                if test.label == PASS and test.parts:
                    test.note = ("Adds up using the lines printed for each part or entity" if split
                                 else "Adds up using only the lines printed on the statement")
                    return test
        test = self._as_printed(st, name, printed, parts, column)
        if signs and test and test.label == PASS:
            test.note = AS_PRINTED
            return test
        return None

    def _as_printed(self, st: Statement, name: str, printed: Term, parts, column: int) -> Test | None:
        """The sum with the signs a reader sees. Not proof by itself: where a company prints its costs without brackets,
        a cost with a wrong sign adds up this way."""
        rows = {r.concept: r for r in reversed(st.rows) if any(r.cells)}
        if st.kind == "balance" or printed.fact.concept not in rows:
            return None
        side = -1 if rows[printed.fact.concept].negate else 1
        seen = [Term(t.label, t.fact, Decimal(side * (-1 if rows[c].negate else 1)))
                for c, w in parts if c in rows for t in self._terms(st, c, column, w)]
        return compare(name, printed, seen) if seen else None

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
            rules, own = self._rules_for(st), self.rules.get(st.role, {})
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
                    found.append((compare(name, printed, present), absent, i))
                # Printed signs count only if they work in every year, or if the plain reading fails in every year,
                # because a wrong rule fails always and a wrong number once.
                seen = [self._as_printed(st, test.name, test.printed, parts, i) for test, _, i in found]
                signs = len(found) > 1 and (all(test.label == REVIEW for test, _, _ in found) or all(t and t.label == PASS for t in seen))
                found = [(self._another_reading(st, test.name, test.printed, parts, i, signs) or test
                          if test.label == REVIEW else test, absent, i) for test, absent, i in found]
                # If the printed signs are the right reading in one year, they also show the real gap in another.
                printed_signs = any(test.note == AS_PRINTED for test, _, _ in found)
                found = [(self._as_printed(st, test.name, test.printed, parts, i) or test
                          if printed_signs and test.label == REVIEW else test, absent) for test, absent, i in found]
                # A missing part excuses a mismatch only if the total never adds up without it. If it does add up
                # in another year, the part isn't needed and the mismatch is real.
                unneeded = [absent for test, absent in found if test.label == PASS]
                for test, absent in found:
                    if test.label == REVIEW and absent and not any(absent <= other for other in unneeded):
                        test.label = CANT
                        test.note = f"No number is reported for: {', '.join(sorted(st.label(c) for c in absent))}"
                    tests.append(test)
                if total not in own and not any(test.label == PASS for test, _ in found):
                    for test, _ in found:
                        test.label = CANT
                        test.note = "The only rule for this total comes from another section and doesn't fit this statement"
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
            if not outside and (part := income.find(NCI_CONTINUING, j)):
                outside = [Term(income.label(NCI_CONTINUING), part)]
            measures = [c for c in NET_INCOME if income.find(c, j)]
            if start == "us-gaap_ProfitLoss" and parent:
                test = compare(name, printed, [Term(income.label(parent.concept), parent), *outside])
                test.note = (test.note + ". " if test.note else "") + "Includes noncontrolling interests"
                tests.append(test)
            elif len(measures) == 1 and not outside:  # only one net income is printed, so the tags mean the same line
                tests.append(compare(name, printed, [Term(income.label(measures[0]), income.find(measures[0], j))]))
            else:
                tests.append(Test(name, CANT, "The two statements use different measures of net income", column))
        return overall(3, tests, "No annual columns found")

    # --- check 4 ---
    def cash(self) -> Result:
        sheet, flow = self.st.get("balance"), self.st.get("cashflow")
        if not sheet or not flow:
            return self._missing("cashflow" if sheet else "balance", 4)
        balances = [r.concept for r in reversed(flow.rows) if not r.dims and any(r.cells)
                    and re.match(r"us-gaap_Cash\w*$", r.concept) and "PeriodIncrease" not in r.concept
                    and all(f.context.start is None for f in r.cells if f)]
        ending = next((c for c in balances if balances.count(c) > 1), next(iter(balances), None))
        if ending is None:
            return Result(4, CANT, "No opening and closing cash lines found on the cash flow statement")
        tests = []
        for i, column in enumerate(flow.columns):
            close = flow.find(ending, i, closing=True)
            opening = flow.find(ending, i)
            if balances.count(ending) == 1:  # printed once, so last year's column holds the opening balance
                before = self.facts.get((ending, opening_context(column)))
                opening = best_fact(before) if before else None
            # Companies with businesses held for sale print two "change" lines; the last leads to closing cash.
            change = next((r.cells[i] for r in reversed(flow.rows)
                           if "PeriodIncreaseDecrease" in r.concept and r.cells[i]), None)
            if close and opening and change and opening is not close:
                tests.append(self._roll_cash(flow, i, close, opening, change))
            j = next((k for k, c in enumerate(sheet.columns) if c.end == column.end), None)
            if j is not None:
                tests.append(self._tie_cash(sheet, j, flow, ending, close))
                for r in flow.rows:  # the balance sheet's cash lines, printed again under the cash flow statement
                    twin = sheet.find(r.concept, j) if r.concept != ending and not r.dims and r.cells[i] else None
                    if twin and r.cells[i].context == twin.context and CASH_LINE.match(r.concept):
                        tests.append(compare(f"{r.label}: cash flow statement = balance sheet", Term(r.label, r.cells[i]),
                                             [Term(sheet.label(r.concept), twin)]))
        return overall(4, tests + self._cash_list(flow, ending), "No year appears on both statements")

    def _cash_list(self, flow, ending) -> list[Test]:
        """Cash lines listed under the cash flow statement, between closing cash and the same total printed again."""
        places = [k for k, r in enumerate(flow.rows) if r.concept == ending and not r.dims and any(r.cells)]
        if len(places) < 3 or places[-1] - places[-2] < 3:  # opening, closing, at least two lines, and the total
            return []
        found = []
        for i in range(len(flow.columns)):
            total, rows = flow.rows[places[-1]], flow.rows[places[-2] + 1:places[-1]]
            parts = [Term(r.label, r.cells[i]) for r in rows if r.cells[i] and not r.dims and r.cells[i].context.start is None]
            if total.cells[i] and parts:
                found.append(compare(f"{total.label} = the cash lines listed above it", Term(total.label, total.cells[i]), parts))
        # As with other breakdowns, if the lines never add up they aren't a full list, so there is nothing to test.
        return found if any(t.label == PASS for t in found) else []

    def _roll_cash(self, flow, i, close, opening, change) -> Test:
        name, printed = "Opening cash + change = closing cash", Term("Closing cash", close)
        parts = [Term("Opening cash", opening), Term("Change in cash", change)]
        first = compare(name, printed, parts)
        rate = [Term(r.label, r.cells[i]) for r in flow.rows
                if "EffectOfExchangeRateOn" in r.concept and r.cells[i] and not r.dims][:1]
        held = [Term(r.label, r.cells[i], Decimal(w)) for r, w in zip(
            [r for r in flow.rows if HELD_CASH.search(r.concept) and not r.dims and any(r.cells)
             and all(f.context.start is None for f in r.cells if f)], (1, -1)) if r.cells[i]]
        for extra, why in ((rate, "the exchange rate line, which the company prints after the change in cash"),
                           (held, "the opening and closing cash of discontinued operations, printed separately"),
                           (rate + held, "the exchange rate line and the cash of discontinued operations")):
            if first.label == REVIEW and extra:
                test = compare(name, printed, parts + extra)
                if test.label == PASS:
                    test.note = f"Matches after adding {why}"
                    return test
        return first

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
        # The same reconciliation printed under the cash flow statement, starting from the balance sheet's own line.
        i = next(k for k, c in enumerate(flow.columns) if c.end == column.end)
        below = [Term(r.label, r.cells[i]) for r in flow.rows if r.cells[i] and not r.dims and r.concept != ending
                 and r.cells[i].context.start is None and r.cells[i].context.end == column.end and not HELD_CASH.search(r.concept)]
        if any(t.fact.value == lines[0].fact.value for t in below):
            for n in range(2, len(below) + 1):
                test = compare(name, printed, below[:n])
                if test.label == PASS:
                    test.note = "Matches using the reconciliation printed under the cash flow statement"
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
        owned = self.facts.get((lines[0].fact.concept, replace(column, dims=OWNED_VIE)))
        for extra in [[], *([t] for t in restricted.values()), *([t] for t in lines[1:])] if owned else []:
            test = compare(name, printed, [lines[0], Term("Cash of consolidated entities", best_fact(owned)), *extra])
            if test.label == PASS:
                test.note = "Matches after adding cash of entities the company controls, which it reports separately"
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
                    found = self._compare_years(st, i, before, before.columns.index(column))
                    self._disclosed(st, column, found, tests)
                    tests += found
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

        def repeated(old_row, now):
            """This year prints last year's balance twice, e.g. closing cash and again as the total of its parts."""
            return st.kind == "cashflow" and now.context.start is None and any(r.concept == old_row.concept and r.cells[i] and r.cells[i].value == now.value
                       and r.cells[i].context.end == now.context.end for r in st.rows)

        def elsewhere(old_row, row):
            was = old_row.cells[j].value
            return bool(was) and any(r is not row and r.cells[i] and abs(r.cells[i].value) == abs(was) and words(r.label) == words(old_row.label)
                                     and len(r.dims) == len(old_row.dims) for r in st.rows)

        for row in st.rows:
            now = row.cells[i]
            if now is None:
                continue
            name = f"{NAMES[st.kind]}: {row.label}"
            by_tag, by_label = (lambda r: (r.concept, r.dims)), (lambda r: (words(r.label), len(r.dims)))
            twin, flip = None, Decimal(1)
            agrees = [r for r in alike(before.rows, row, by_label) if r.cells[j] and now.value and id(r) not in matched
                      and r.cells[j].unit == now.unit and r.cells[j].value == now.value]
            for key in (by_tag, by_label):  # a company may change a line's tag but keep its wording
                here = alike(st.rows, row, key)
                there = [r for r in alike(before.rows, row, key) if r.cells[j] and r.cells[j].unit == now.unit]
                if there and (len(here) == len(there) or key is by_tag):
                    twin = there[min(here.index(row), len(there) - 1)]
                    if key is by_tag and twin.cells[j].value != now.value:
                        # The tag was used on another line last year: use the line with the same date and amount.
                        twin = next((r for r in before.rows if r.cells[j] and now.value and r.cells[j].value == now.value
                                     and r.cells[j].unit == now.unit and (r.concept == row.concept or repeated(r, now))
                                     and (r.cells[j].context.start, r.cells[j].context.end)
                                     == (now.context.start, now.context.end)), twin)
                        if twin.cells[j].value != now.value and agrees:
                            twin = agrees[0]  # the wording and the amount agree, only the tag moved to another line
                        elif by_label(twin) != by_label(row) and abs(twin.cells[j].value) != abs(now.value) and elsewhere(twin, row):
                            twin = None  # last year's line is still here, on another row, with its wording and amount
                            continue
                    if key is by_label and (id(twin) in matched or any(
                            r is not row and by_tag(r) == by_tag(twin) and r.cells[i] and same_amount(r.cells[i], twin.cells[j])
                            and not same_amount(now, twin.cells[j]) for r in st.rows)):
                        twin = None  # last year's line is already matched, or its tag and amount are on another line now
                        continue
                    if twin.negate != row.negate and (key is by_label or twin.cells[j].value == -now.value):
                        flip = Decimal(-1)  # the same printed number, tagged with the opposite sign
                    break
            weightless = bool(row.dims) and st.find(row.concept, i) is not None  # already counted in its total
            if twin:
                matched.add(id(twin))
                same_line[twin.concept] = row.concept
                test = compare(name, Term(row.label, now), [Term("Last year's filing", twin.cells[j], flip)])
                self._change_of_units(test)
                if test.label == REVIEW and now.value == -twin.cells[j].value:
                    side, before_side = in_brackets(self.report, now), in_brackets(self.last_year, twin.cells[j])
                    if side is not None and side == before_side:
                        test.label, test.note = PASS, "Printed the same way in both filings; only the sign in the data differs"
                delta = Decimal(0) if test.label != REVIEW else test.difference
            else:
                delta = now.value
                fresh.add(row.concept)
                noted = old_facts.get((row.concept, now.context))
                if noted:
                    test = compare(name, Term(row.label, now), [Term("Last year's filing", best_fact(noted))])
                    test.note = (test.note + ". " if test.note else "") + "New line; last year's figure is from its notes"
                    # A note can use the same tag for a different amount. A figure that is only somewhat off still counts.
                    if test.label == REVIEW and abs(test.difference) > abs(test.parts[0].fact.value) / 2:
                        test.label, test.note = CANT, "New line: last year's notes use its tag for a different amount"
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

    def _change_of_units(self, test: Test) -> None:
        """The same figure in different units: last year's tag left out its thousands, or this year's filing is the
        first to round to thousands, where totals can shift by a unit or two to keep adding up."""
        now, was = test.printed.fact, test.parts[0].fact
        if test.label != REVIEW or now.unit not in ("USD", "shares") or not was.value or not now.value:
            return
        if abs(now.value / was.value) in (1000, 1_000_000) or abs(was.value / now.value) in (1000, 1_000_000):
            test.label = EXPLAINED
            test.note = f"The printed digits are the same; {'last' if abs(now.value) > abs(was.value) else 'this'} year's data left out the thousands or millions"
        elif now.unit != "USD":
            return
        elif rounding(now) >= 500 and rounding(was) < 1 and abs(test.difference) <= rounding(now) * 4:
            test.label, test.note = PASS, "Within rounding: this year's filing is the first to round this figure"
        elif same_amount(now, was):
            test.label, test.note = PASS, "Within rounding: one of the two figures is rounded to thousands"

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
        # A new subtotal is only a new way to group the same lines, so look through it to those lines.
        for total, parts in list(rules.items()):
            for c, w in parts:
                if c in fresh and c in rules and c != total and any(p in same_line.values() for p, _ in rules[c]):
                    rules[total] = [x for x in rules[total] if x[0] != c] + [(p, w * v) for p, v in rules[c]]
        unit = max(rounding(t.printed.fact) for t in changed) * 2
        split = {r.concept for s in (st, before) for r in s.rows if r.dims} - {r.concept for r in st.rows if not r.dims and any(r.cells)}

        def balanced(total):
            movers = [w * moves.get(c, 0) for c, w in rules[total]]
            return any(movers) and abs(sum(movers) - moves.get(total, 0)) <= unit

        both = ("us-gaap_Assets", "us-gaap_LiabilitiesAndStockholdersEquity")
        grossed = (st.kind == "balance" and moves.get(both[0], 0) and moves.get(both[0]) == moves.get(both[1])
                   and not any(moves.get(c) for c in EQUITY))

        def balanced_in_full(total):
            """The same, using only lines printed as one figure. Lines split by entity can't be matched when the names
            of the entities change, but the changes in the others must still agree with the total to the dollar."""
            movers = [w * moves.get(c, 0) for c, w in rules[total] if c not in split]
            return any(movers) and total not in split and abs(sum(movers) - moves.get(total, 0)) <= unit

        def path(total, seen=()):
            """From a total up to one that didn't move, through totals whose changes agree."""
            if not moves.get(total, 0) or (grossed and total in both):
                return [total]
            for above, parts in rules.items():
                if above not in seen and total in dict(parts) and balanced(above):
                    if up := path(above, (*seen, total)):
                        return [total, *up]
            return []

        def bottom_line(movers):
            """Total equity or net income changed. Moving amounts between lines can't do that."""
            return next((name for name, group in (("total equity", EQUITY), ("net income", NET_INCOME))
                         if abs(sum(moves.get(c, 0) for c in movers if c in group)) > unit), None)

        quotes = None
        for t in changed:
            concept, dims = t.printed.fact.concept, t.printed.fact.context.dims
            whole = replace(t.period, dims=())
            if dims and whole in st.columns and st.find(concept, st.columns.index(whole)) is not None:
                continue  # part of a line that is printed in full, so no total depends on it
            uses = [x for x, parts in rules.items() if x == concept or concept in dict(parts)]
            t.in_step = bool(uses) and all(balanced(x) or balanced_in_full(x) for x in uses)
            home = next((x for x, parts in rules.items() if concept in dict(parts) and balanced(x) and path(x)), None)
            if home is None and grossed and concept in both:
                home = concept
            if home is None:
                self._absorbed(t, st, before, moves, fresh, rules)
                continue
            way = path(home)
            movers = {c for x in way for c, _ in rules.get(x, []) if moves.get(c)}
            if changed_total := bottom_line(movers):
                t.note = f"The change goes along with a change in {changed_total}, which moving amounts between lines can't cause"
                continue
            if quotes is None:
                sale = any(re.search(r"HeldForSale|DisposalGroup", c) for c in moves if moves[c])
                quotes = passages.reasons(self.report, sale)
            t.evidence = passages.rank(quotes, t.printed.label)[:2]
            t.note = ("Total assets rose or fell by exactly as much as total liabilities; equity is unchanged"
                      if grossed and way[-1] in both else
                      f"Amounts moved between lines; {st.label(way[-1])} is unchanged")
            if t.evidence:
                t.label = EXPLAINED
            elif any(c in fresh for c in movers) and not grossed:
                t.label = EXPLAINED
                t.note += ". A line was split or combined"
            else:
                t.note += ", but the filing gives no reason"

    def _absorbed(self, t, st, before, moves, fresh, rules) -> None:
        """A line that changed by exactly the amount of a dropped or new line, when no total explains it."""
        half = max(rounding(t.printed.fact), Decimal("0.5"))
        dollar = Decimal(half < 1)  # printed to the dollar: each figure is rounded by itself, so a difference can be one off
        own = {t.printed.fact.concept, t.parts[0].fact.concept}
        # With a company rule that uses the line, the rule should have shown it, so only a long number is no coincidence.
        digits = 200 if any(t.printed.fact.concept in dict(parts) for parts in rules.values()) else 20
        other = next((c for c in sorted(fresh - own) if moves.get(c) and abs(abs(moves[c]) - abs(t.difference)) <= dollar
                      and abs(t.difference) > half * digits), None)
        if other:
            label = before.label(other) if any(r.concept == other for r in before.rows) else st.label(other)
            t.label, t.note = EXPLAINED, f"Changed by exactly the amount of a line that was added or dropped: {label}"
            t.evidence = passages.rank(passages.reasons(self.report), t.printed.label)[:2]

    def _adds_up(self) -> dict:
        """For each statement, line and year: whether every subtotal that uses the line adds up."""
        if self._sums is None:
            self._sums = {}
            for test in self.subtotals().tests:
                if test.printed and test.label in (PASS, REVIEW):
                    for term in [test.printed, *test.parts]:
                        key = (test.name.split(":")[0], term.fact.concept, term.fact.context.dims, term.fact.context.end, term.fact.value)
                        self._sums[key] = self._sums.get(key, True) and test.label == PASS
            for test in self.cash().tests:  # opening cash + change = closing cash also shows that a line fits
                if test.label == PASS and test.name.startswith("Opening cash"):
                    for term in [test.printed, *test.parts]:
                        self._sums.setdefault((NAMES["cashflow"], term.fact.concept, (), term.fact.context.end, term.fact.value), True)
        return self._sums

    def _disclosed(self, st: Statement, column: Context, tests: list[Test], earlier: list[Test]) -> None:
        """A change the filing says it made on purpose: a restatement, a new accounting rule or a discontinued business.
        The sentence alone is not enough. Every subtotal using the line must add up in both filings, or the changes in
        the line, its total and the total's other parts must agree to the dollar."""
        changed = [t for t in tests if t.label == REVIEW]
        if not changed:
            return
        moved = {(t.printed.fact.concept, t.period.end) for x in (earlier, tests) for t in x if t.printed and t.parts
                 and t.difference and t.label != PASS and t.period and t.printed.fact.concept in {*NET_INCOME, *EQUITY}}
        same_income = not any(end == column.end for _, end in moved)
        quotes = passages.restatements(self.report, st.kind, same_income)
        general = passages.reasons(self.report) if same_income and not quotes else []  # names no statement, so the amounts must do more
        if self._last is None:
            self._last = Auditor(self.last_year)
        for t in changed:
            now, was = ((NAMES[st.kind], x.fact.concept, x.fact.context.dims, column.end, x.fact.value) for x in (t.printed, t.parts[0]))
            if quotes and (t.in_step or (self._adds_up().get(now) and self._last._adds_up().get(was))):
                t.label, t.evidence = EXPLAINED, passages.rank(quotes, t.printed.label)[:2]
                t.note = "The filing says it changed its earlier figures, and the changed figures add up"
            elif general and t.in_step:
                t.label, t.evidence = EXPLAINED, passages.rank(general, t.printed.label)[:2]
                t.note = "The filing says it rearranged earlier figures; this line and its total changed by amounts that agree"
        whole = {t.printed.fact.concept for t in tests if t.label == EXPLAINED and t.evidence and not t.printed.fact.context.dims}
        for t in changed:
            if t.label == REVIEW and t.printed.fact.context.dims and t.printed.fact.concept in whole:
                t.label, t.note = CANT, "Part of a line the filing says it changed, with no sum to confirm the part's new figure"
        if st.kind == "cashflow":
            self._follows_change_in_cash(tests)
        if st.kind == "income":
            self._follows_net_income(tests)
            self._per_share(tests)

    def _follows_change_in_cash(self, tests: list[Test]) -> None:
        """Closing cash that moved by exactly as much as the change in cash, whose own change is explained. Opening cash must
        be unchanged, so the year still adds up."""
        moved = [t for t in tests if t.printed and t.parts and t.label == EXPLAINED and t.evidence and t.difference
                 and "PeriodIncrease" in t.printed.fact.concept and t.period.start]
        for change, t in product(moved, tests):
            if t.label == REVIEW and t.parts and "Cash" in t.printed.fact.concept and (t.period.start, t.period.end) == (None, change.period.end):
                if t.difference == change.difference and self._adds_up().get((NAMES["cashflow"], t.printed.fact.concept, (), t.period.end, t.printed.fact.value)):
                    t.label, t.evidence = EXPLAINED, change.evidence
                    t.note = "Changed by exactly as much as the year's change in cash, whose change is explained"

    def _follows_net_income(self, tests: list[Test]) -> None:
        """Per-share or per-class income that changed in exact proportion to an explained change in net income."""
        nets = [t for t in tests if t.printed and t.printed.fact.concept in NET_INCOME and t.label == EXPLAINED
                and t.evidence and t.parts and t.parts[0].fact.value]
        for net, t in product(nets, tests):
            ratio = net.printed.fact.value / net.parts[0].fact.value
            if t.label == REVIEW and t.printed.fact.unit in ("USD", "USD/shares"):
                now, was = t.printed.fact, t.parts[0].fact
                if abs(was.value * ratio - now.value) <= rounding(now) + abs(ratio) * rounding(was) + abs(now.value) / 10000:
                    t.label, t.evidence = EXPLAINED, net.evidence
                    t.note = "Changed in the same proportion as net income, whose change is explained"

    def _per_share(self, tests: list[Test]) -> None:
        """Earnings per share moved between continuing and discontinued operations, with the total unchanged."""
        for word in ("Basic", "Diluted"):
            pair = [t for t in tests if t.printed and t.parts and t.printed.fact.unit == "USD/shares" and t.difference
                    and word in t.printed.fact.concept and re.search("Continuing|Discontinued", t.printed.fact.concept)]
            allowed = sum((rounding(x.fact) for t in pair for x in (t.printed, t.parts[0])), Decimal(0))
            source = next((t for t in tests if t.label == EXPLAINED and t.evidence), None)
            if len(pair) == 2 and source and abs(sum(t.difference for t in pair)) <= allowed:
                for t in pair:
                    t.label, t.evidence = EXPLAINED, source.evidence
                    t.note = "Moved between continuing and discontinued operations; the two still add to the same total"

    def _stock_dividend(self, changed: list[Test]) -> None:
        """A dividend paid in shares raises every earlier share count and lowers every earlier per-share figure by one rate.
        The filing has to say so, and the rate has to be the one it states or the one its own share counts changed by."""
        quotes = passages.stock_dividend(self.report)[:2]
        open_tests = [t for t in changed if t.label == REVIEW and t.parts[0].fact.value and t.printed.fact.value]
        if not quotes or not open_tests:
            return
        stated = {1 + Decimal(p) / 100 for p in passages.stock_dividend_rates(self.report)}
        for t in open_tests:
            now, was = t.printed.fact, t.parts[0].fact
            if now.unit not in ("shares", "USD/shares"):
                continue
            counts = {now_shares / was_shares for now_shares, was_shares in self._share_counts(t.period)}
            for rate in stated | {c for c in counts if 1 < c < 2}:
                if now.unit == "shares":
                    fits = rate in stated and abs(was.value * rate - now.value) <= now.value / 1000
                else:
                    cent = Decimal("0.005")
                    fits = abs(was.value / rate - now.value) <= cent + cent / rate
                if fits:
                    t.label, t.evidence = EXPLAINED, quotes
                    t.note = f"Restated for stock dividends, which raised the number of shares by {(rate - 1) * 100:.2f}%"
                    break

    def _share_counts(self, period: Context) -> list[tuple[Decimal, Decimal]]:
        """Weighted average shares for one year: as this filing has them and as last year's filing did."""
        old = self.last_year.package.facts
        return [(best_fact(found).value, best_fact(old[key]).value) for key, found in self.facts.items()
                if key[1] == replace(period, dims=()) and re.search(r"WeightedAverageNumberOf\w*Shares\w*Outstanding", key[0])
                and key in old and best_fact(old[key]).value > 0]

    def _stock_split(self, changed: list[Test]) -> None:
        changed = [t for t in changed if t.parts]
        if not changed:
            return
        ratios = {f.value for (c, _), fs in self.facts.items() if "StockSplitConversionRatio" in c for f in fs}
        ratios = {r if r > 1 else 1 / r for r in ratios if r > 0} | set(map(Decimal, passages.split_ratios(self.report)))
        quotes = passages.stock_split(self.report)[:2]
        done = False
        for t in changed:
            now, was = t.printed.fact, t.parts[0].fact
            if now.unit not in ("shares", "USD/shares") or not now.value or not was.value:
                continue
            for r in ratios - {Decimal(1)}:
                for factor, kind in ((r, "stock split"), (1 / r, "reverse stock split")):
                    grew = factor if now.unit == "shares" else 1 / factor
                    cent = Decimal("0.005")  # per-share figures are rounded to the cent even when tagged as exact
                    allowed = cent + grew * cent if now.unit == "USD/shares" else abs(now.value) / 100
                    if t.label == REVIEW and abs(was.value * grew - now.value) <= allowed:
                        shown = f"{r.normalize():f}-for-1" if kind == "stock split" else f"1-for-{r.normalize():f}"
                        t.label, t.note, t.evidence, done = EXPLAINED, f"Restated for a {shown} {kind}", quotes, True
        self._stock_dividend(changed)
        # A split also moves money between par value and paid-in capital, leaving equity unchanged.
        for t in changed:
            if done and quotes and t.label == REVIEW and "is unchanged" in t.note and re.search(
                    r"us-gaap_(CommonStock\w*Value|AdditionalPaidInCapital)", t.printed.fact.concept):
                t.label, t.evidence = EXPLAINED, quotes
                t.note = "The stock split moved this between par value and paid-in capital; total equity is unchanged"
        shares = [t for t in changed if t.label == REVIEW and t.printed.fact.unit == "shares"]
        restated = passages.share_restatement(self.report)[:2] if shares else []
        for t in shares:
            if restated and sum(o.difference == t.difference and o.period == t.period for o in shares) > 1:
                t.label, t.evidence = EXPLAINED, restated
                t.note = "Basic and diluted share counts were restated by the same number of shares"


def same_amount(a: Fact, b: Fact) -> bool:
    """Equal, or one is printed to the dollar and the other is the same figure rounded to thousands."""
    one_rounded = (a.value % 1000 == 0) != (b.value % 1000 == 0)
    return a.unit == b.unit and bool(a.value) and (a.value == b.value or (
        a.unit == "USD" and one_rounded and abs(a.value - b.value) <= 500 and min(abs(a.value), abs(b.value)) >= 100_000))


def in_brackets(report: Report, fact: Fact) -> bool | None:
    """Whether the filing's own page prints the number in brackets. None if the number isn't found on a page."""
    for body in report.package.documents.values():
        at = body.find(f'id="{fact.fact_id}"'.encode()) if fact.fact_id else -1
        if at >= 0:
            before = re.sub(rb"<[^>]*>|&nbsp;|&#160;|\s", b"", body[max(0, at - 1500):body.rfind(b"<", 0, at)])
            return before.endswith((b"(", b"&#40;"))
    return None


@lru_cache(maxsize=None)
def words(label: str) -> str:
    return re.sub(r"\W+", " ", re.sub(r"\d", "", label)).strip().lower()


def money(value: Decimal) -> str:
    """Amounts in millions when they are whole or large enough, otherwise in full."""
    if abs(value) >= 1_000_000 and value % 100_000 == 0:
        return f"{(value / 1_000_000).normalize():,f}M"
    return f"{value.normalize():,f}"
