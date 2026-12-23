"""Step 1 of choosing Phase 3 companies: put every listed company in a random order nobody picked.

The order comes from the frozen checks' commit id, so it can be reproduced and can't be steered by hand.
Industry, size and split are filled in later by the written rule in PHASE3.md, taking companies in this order.
"""
import csv
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from auditor.download import COMPANIES  # noqa: E402
from auditor.edgar import Edgar  # noqa: E402

SEED = "3d55e74a914b580305f228c110250c037cc06815"  # git tag checks-v1
OLD_REGISTRANTS = {34088}  # Exxon Mobil's registrant before its 2026 reorganization


def order(companies: list[dict], excluded: set[int], seed: str = SEED) -> list[dict]:
    first = {}
    for c in companies:
        first.setdefault(c["cik_str"], c)  # one row per company, however many share classes it lists
    kept = [c for cik, c in first.items() if cik not in excluded]
    return sorted(kept, key=lambda c: hashlib.sha256(f"{seed}:{c['cik_str']}".encode()).hexdigest())


if __name__ == "__main__":
    edgar = Edgar(offline=True)
    companies = list(edgar.json("https://www.sec.gov/files/company_tickers.json").values())
    used = {edgar.company_cik(t) for t in COMPANIES} | OLD_REGISTRANTS
    drawn = order(companies, used)
    out = Path(__file__).parent / "draw_order.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["draw", "cik", "ticker", "company"])
        w.writerows([n, c["cik_str"], c["ticker"], c["title"]] for n, c in enumerate(drawn, 1))
    print(len(drawn), "companies in", out)
    for n, c in enumerate(drawn[:40], 1):
        print(n, c["ticker"], c["title"])
