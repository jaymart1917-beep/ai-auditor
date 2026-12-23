"""Downloads the SEC's list of all filings (no financial statements) and picks the Phase 3 companies by the rule in PHASE3.md.

Run by download-phase3-list.cmd. Safe to run again: it keeps what it already has.
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import time
import zipfile
from pathlib import Path

import requests

from auditor.edgar import DATA, Edgar, EdgarError, load_contact

URL = "https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip"
ZIP = DATA / "phase3" / "submissions.zip"
GB = 10 ** 9
KEEP_FREE = 50 * GB
FILINGS_LATER = 20 * GB  # up to 540 filings at about 20 MB, 10 MB of working copies each, and the number summaries
UNZIPS_TO = 20  # guess used only until the zip's own index gives the exact size
CLUSTER = 4096  # Windows gives every file a whole number of these


class NotEnoughSpace(RuntimeError):
    pass


def unzipped_size(path: Path) -> int:
    """Disk space the zip's files would take if unzipped."""
    with zipfile.ZipFile(path) as z:
        return sum(-(-i.file_size // CLUSTER) * CLUSTER for i in z.infolist())


def check_space(free: int, still_to_download: int, unzipped: int, log) -> None:
    needed = still_to_download + unzipped + FILINGS_LATER
    log(f"Disk space: {free / GB:.0f} GB free. Needed at most: {needed / GB:.0f} GB "
        f"(download {still_to_download / GB:.1f}, unzipped {unzipped / GB:.1f}, filings later {FILINGS_LATER / GB:.0f}).")
    if free - needed < KEEP_FREE:
        raise NotEnoughSpace(f"Stopped. This would leave less than {KEEP_FREE / GB:.0f} GB free.")


def download(path: Path, log, session=None, free=None) -> None:
    """Fetch the zip in one request. A partial file never gets the final name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    free = free or (lambda: shutil.disk_usage(path.parent).free)
    headers = {"User-Agent": f"AI Auditor {load_contact()}", "Accept-Encoding": "identity"}
    partial = path.with_suffix(".part")
    # Redirects are refused because they would carry the contact to another host.
    with (session or requests).get(URL, headers=headers, timeout=60, stream=True, allow_redirects=False) as r:
        if r.status_code != 200:
            raise EdgarError(f"The SEC returned {r.status_code} for its filing list. Wait 10 minutes and try again.")
        size = int(r.headers.get("Content-Length", 0))
        check_space(free(), size or 3 * GB, (size or 3 * GB) * UNZIPS_TO, log)
        done, shown, digest = 0, time.time(), hashlib.sha256()
        with open(partial, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if time.time() - shown > 10:
                    shown = time.time()
                    log(f"    {done / GB:.2f} of {size / GB:.2f} GB")
    if (size and done != size) or not zipfile.is_zipfile(partial):
        partial.unlink()
        raise EdgarError("The filing list arrived incomplete. Run this again.")
    partial.replace(path)
    log(f"    Saved {done / GB:.2f} GB, sha256 {digest.hexdigest()}")


def main() -> int:
    from . import choose

    ZIP.parent.mkdir(parents=True, exist_ok=True)
    with open(ZIP.parent / "log.txt", "w", encoding="utf-8") as file:
        def log(text=""):
            print(text, flush=True)
            print(text, file=file, flush=True)

        started = time.time()
        try:
            if ZIP.exists():
                log("Step 1 of 3: the SEC's filing list is already here.")
            else:
                log("Step 1 of 3: downloading the SEC's filing list (no financial statements)")
                download(ZIP, log)
            check_space(shutil.disk_usage(ZIP.parent).free, 0, unzipped_size(ZIP), log)
            choose.run(Edgar(), ZIP, log)
        except (EdgarError, NotEnoughSpace, requests.RequestException, zipfile.BadZipFile, OSError) as e:
            log(f"\nPROBLEM: {e}")
            return 1
        log(f"\nFINISHED in {time.time() - started:.0f} seconds. No 10-K was downloaded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
