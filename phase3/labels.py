"""Writes phase3/labels.csv: what each of the 60 corrected filings really is. Decided by reading the filings, before any check ran.

Every quote must exist word for word in the linked filing, or nothing is written.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from urllib.parse import quote

from lxml import html

from auditor.edgar import DATA, Edgar
from auditor.passages import squash

HERE = Path(__file__).parent
REAL, NOT, UNCLEAR = "real correction", "not a correction", "unclear"
# (place in corrected.csv, label, which filing the quote is in, quote, reason)
LABELS = [
    (1, REAL, "correction", "errors in its lease accounting related to tenant improvement allowances", "Lease accounting errors; 2023 restated"),
    (2, REAL, "correction", "did not properly apply the guidance under ASC 810-10-45-23", "Equity was split wrongly between shareholders and minority owners; revised"),
    (3, REAL, "correction", "needed to restate our audited financial statements for the year ended June 30, 2023", "Cash flow, cost and lease errors; restated"),
    (4, NOT, "correction", "Westminster is reflected as discontinued operations", "The later number is income from continuing operations only, after a business was sold"),
    (5, REAL, "correction", "management identified a material error in the previously reported financial statements", "Convertible notes were accounted for wrongly; restated"),
    (6, REAL, "correction", "to correct accrued costs and expenses as of December 31, 2022", "Expenses were left out; restated"),
    (7, NOT, "correction", "the Share Exchange is treated as a reverse acquisition", "The later numbers belong to a different business that took over the company"),
    (8, REAL, "correction", "These adjustments as of December 31, 2024 result in an increase to liabilities", "Liabilities were too low; restated"),
    (9, REAL, "correction", "years ended June 30, 2023 (Restated)", "Every statement is marked Restated, though the filing gives little detail"),
    (10, REAL, "correction", "related to the under recognition of revenue during the year ended December 31, 2022", "2022 revenue was too low, which carried into 2023; restated"),
    (11, REAL, "correction", "management identified an error in the Company’s historical consolidated financial statements", "Error found while preparing the next quarter; restated"),
    (12, REAL, "correction", "errors in the classification of certain amounts within its 2024 consolidated statement of cash flows", "Cash flows were put in the wrong section; restated"),
    (13, REAL, "correction", "should be recognized on a straight line basis over the life of the contract", "Contract revenue was recorded in the wrong years; restated"),
    (14, NOT, "original", "SCOTT’S LIQUID GOLD-INC.", "The original belongs to Scott's Liquid Gold. The later numbers are Horizon Kinetics', after they merged"),
    (15, REAL, "correction", "to correct an error related to its inventory valuation", "Inventory was valued wrongly; restated"),
    (16, REAL, "correction", "previously used the proportionate method of consolidation", "A joint venture was consolidated the wrong way; restated"),
    (17, REAL, "correction", "certain accounting errors were identified relating primarily to stock-based compensation", "Stock pay and debt gain errors; restated"),
    (18, REAL, "correction", "the historical presentation of the redeemable non-controlling interest", "Minority interest and receivables were shown in the wrong place; restated"),
    (19, UNCLEAR, "correction", "Certain prior year amounts have been reclassified", "A general reclassification note, but it doesn't explain why operating cash flow went from -1,375 to 0"),
    (20, UNCLEAR, "correction", "net cash used in operations of $2,581,539", "The number first changed a week after the original, and the later restatement doesn't mention the old one"),
    (21, REAL, "correction", "resulted in an overstatement of property, plant and equipment, net", "Assets due for demolition were kept on the books; restated"),
    (22, REAL, "correction", "to restate for the effects of material errors in the previously issued financial statements", "Preferred stock and warrants were classified wrongly; restated"),
    (23, NOT, "original", "Net loss $(2,878,090", "Both filings print the same loss. Only the hidden tag had the wrong sign, plus $2 of rounding"),
    (24, NOT, "correction", None, "A $1 rounding difference"),
    (25, REAL, "correction", "to correct errors related to the accounting treatment of a royalty transaction", "A royalty sale should have been recorded as debt; restated"),
    (26, REAL, "correction", "have been restated for an omitted accrual", "An expense was left out; restated"),
    (27, REAL, "correction", "to reflect the correction of the calculation of the carrying value of invested capital", "Goodwill loss was too low by $26.5 million; restated"),
    (28, REAL, "correction", "has corrected this error by restating the prior period financial statements", "Sales tax owed was left out; restated"),
    (29, REAL, "correction", "inadvertently failed to record a derivative liability", "A $1.3 million liability was left out; corrected"),
    (30, REAL, "correction", "to correct misstatements of the following line items", "Loan cash flows were in the wrong sections; restated"),
    (31, NOT, "correction", "accounted for as a reverse recapitalization", "The original belongs to a blank-check company. The later numbers are Sunergy's, after they merged"),
    (32, REAL, "correction", "The restatement corrects errors that were identified as a result of an investigation", "Errors found by an investigation; restated"),
    (33, UNCLEAR, "original", "NET INCOME / (LOSS) $(40,662,716)", "It did restate, but net loss is printed the same in both. Only the hidden tag's sign and $3,330 of equity changed"),
    (34, REAL, "correction", "resulted in an overstatement of sales, premature recognition of sales", "Employees in Dubai overstated sales; restated"),
    (35, REAL, "correction", "the omission of accrual of US sales tax liabilities", "Sales tax owed was left out; revised"),
    (36, UNCLEAR, "correction", None, "Operating cash flow went from 3,821 to 3,868 thousand with no explanation found"),
    (37, REAL, "correction", "an error in accounting treatment of certain private label mortgage securitization trusts", "Mortgage trusts should have been included; restated"),
    (38, REAL, "correction", "the Company has restated its 2024 financial statements to correct an error", "Customer loan cash flows were in the wrong section; restated"),
    (39, REAL, "correction", "improperly applying accounting guidance on the share-based payments", "Stock pay, interest and minority interest errors; restated"),
    (40, REAL, "correction", "identified an error related to the classification of amounts", "Broker balances were put on the wrong line; restated"),
    (41, REAL, "correction", "to correct errors in the determination and application of overhead burden rates", "Inventory costs were too high; restated"),
    (42, REAL, "correction", "which should have been expensed in the period incurred", "Costs were recorded as assets; restated"),
    (43, REAL, "correction", "it was determined that loss was unintentionally overstated", "The loss on separating a subsidiary was too big; restated"),
    (44, REAL, "correction", "contained an error as summarized below", "Tax owed was too low; revised as a small error"),
    (45, REAL, "correction", "related to cumulative misstatements of $2.8 million, pretax, of deferred origination costs", "Loan costs and interest were overstated; restated"),
    (46, REAL, "correction", "failure to recognize contingent legal fees incurred during the fourth quarter of 2023", "Legal fees were left out; restated"),
    (47, REAL, "correction", "the Company has restated its 2024 and 2023 financial statements", "Errors at a German subsidiary; restated"),
    (48, NOT, "correction", "Legacy Abpro became a wholly owned subsidiary of the Company", "The original belongs to a blank-check company. The later numbers are Abpro's, after they merged"),
    (49, REAL, "correction", "resulting in a decrease in assets of $11,898", "Preferred stock, payables and well costs were wrong; revised"),
    (50, REAL, "correction", "to correct errors identified in the course of the re-audit", "Lease, licence and expense errors; restated"),
    (51, REAL, "correction", "identified an error with respect to revenue recognition related to price concession", "Price discounts were left out of revenue; restated"),
    (52, REAL, "correction", "The corrections relate to the valuation of ZenaTech, Inc. securities", "Shares received in a sale were valued wrongly; corrected"),
    (53, REAL, "correction", "have been restated to correct certain errors", "Timing and stock pay errors; restated"),
    (54, UNCLEAR, "original", "Net loss $(1,707,481)", "Both print the same loss, only the hidden tag's sign differs. Operating cash flow also changed, and the note doesn't explain it"),
    (55, REAL, "correction", "to correct an error in its assessment of the realizability of deferred tax assets", "Tax assets were too high; restated"),
    (56, REAL, "correction", "being incorrectly included in prepaid and other current assets", "Showroom costs were on the wrong line, plus other small errors; revised"),
    (57, REAL, "correction", "incorrect classification of amounts due to the Company", "Revenue and contract errors; restated"),
    (58, REAL, "correction", "errors in the calculation of its excess and obsolete inventory reserves", "Inventory was too high; restated"),
    (59, REAL, "correction", "is restating its previously issued consolidated financial statements", "Problems found at its Lugano business; restated"),
    (60, REAL, "correction", "certain debt previously characterized as long-term debt, as short-term debt instead", "Debt and investment errors; restated"),
]


def reading(edgar: Edgar, base: str) -> dict[str, str]:
    """{address: visible text} of a filing's saved pages."""
    pages = {}
    for (url,) in edgar.db.execute("SELECT url FROM cache WHERE url LIKE ? AND url LIKE '%.htm'", (base + "%",)).fetchall():
        if not re.search(r"/R\d+\.htm$", url):
            root = html.fromstring(edgar.get(url))
            for hidden in root.xpath('//*[local-name()="ix:header" or local-name()="header"]'):
                hidden.drop_tree()
            pages[url] = squash(root.text_content())
    return pages


def main() -> None:
    edgar = Edgar(offline=True)
    with open(HERE / "corrected.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [n for n, *_ in LABELS] == list(range(1, len(rows) + 1))
    saved = {(x["cik"], x["role"]): x for x in json.loads((DATA / "phase3" / "filings.json").read_text(encoding="utf-8"))
             if "corrected" in x["set"] and "cik" in x}
    changed_after = {a: x["filed"] for (_, role), x in saved.items() if role == "correction" for a in [x["accession"]]}
    out = []
    for (n, label, where, phrase, reason), r in zip(LABELS, rows):
        cik = int(r["cik"])
        later = saved[cik, "correction"]
        source = later if where == "correction" else saved[cik, "10-K"]
        pages = reading(edgar, f"https://www.sec.gov/Archives/edgar/data/{cik}/{source['accession'].replace('-', '')}/")
        if phrase:
            found = [u for u, text in pages.items() if phrase in text]
            if not found:
                raise SystemExit(f"{n} {r['company']}: this phrase isn't in the filing: {phrase}")
            link = f"{found[0]}#:~:text={quote(phrase, safe='')}"
        else:
            link = max(pages, key=lambda u: len(pages[u]))
        before = changed_after[later["accession"]] < r["notice_filed"]
        out.append({"number": n, "set": r["set"], "cik": cik, "company": r["company"], "label": label,
                    "changed_only_before_notice": "yes" if before else "no", "reason": reason, "quote": phrase or "", "source": link,
                    "original": r["accession"], "correction": later["accession"], "what_changed": r["what_changed"]})
    with open(HERE / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(f"{len(out)} labels written")


if __name__ == "__main__":
    main()
