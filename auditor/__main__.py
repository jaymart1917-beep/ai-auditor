"""Usage: python -m auditor TICKER [--offline]"""
import argparse
import sys

from .edgar import CONFIG, ROOT, Edgar, EdgarError, load_contact, save_contact
from .render import page
from .statements import load
from .verify import compare


def ask_for_contact() -> None:
    """First run only: the user types the contact email the SEC asks automated tools for."""
    try:
        load_contact()
    except EdgarError:
        print("The SEC asks automated tools for a contact email.")
        print(f"It is saved only in {CONFIG.name} and sent only to sec.gov.")
        try:
            while not save_contact(input("Your email: ")):
                print("That doesn't look like an email address. Try again.")
        except EOFError:
            print()  # no keyboard attached; the next step explains what is missing


def main() -> int:
    ap = argparse.ArgumentParser(prog="auditor")
    ap.add_argument("ticker")
    ap.add_argument("--offline", action="store_true", help="use cached files only")
    args = ap.parse_args()
    if not args.offline and sys.stdin.isatty():
        ask_for_contact()
    try:
        edgar = Edgar(offline=args.offline)
        report = load(edgar, edgar.latest_10k(args.ticker))
    except EdgarError as e:
        print(e, file=sys.stderr)
        return 1
    out = ROOT / "reports" / f"{report.filing.ticker}-{report.filing.accession}.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(page(report), encoding="utf-8")
    for s in report.statements:
        print(f"{s.title}: {len(s.rows)} rows, {len(s.columns)} periods")
        if not s.sec_view:
            print("  No SEC version to compare with")
            continue
        try:
            matched, problems = compare(s, edgar.get(s.sec_view))
        except ValueError as e:
            print(f"  Couldn't compare with the SEC's version: {e}")
            continue
        print(f"  {matched} numbers match the SEC's version, {len(problems)} differences")
        for line in problems:
            print("   -", line)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
