"""Keeps the approved held-out run going and writes down everything that happens to it.

    python -m phase3.heldout_watch

It only starts `python -m phase3.heldout run`, which continues from the saved filings. After a crash it waits a minute and continues.
If two tries in a row save nothing new, it stops, because then something needs fixing. It pauses while Rocket League is open.
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

from . import turns
from .heldout import APPROVED, FINGERPRINT, OUT, ROOT
from .choose import HERE

LOG = OUT.parent / "heldout-log.txt"  # everything the run prints
EVENTS = HERE / "heldout-events.txt"  # starts, pauses, crashes and the end
GAME, QUIET = "rocketleague.exe", 600


def note(text: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}"
    print(line, flush=True)
    for file in (EVENTS, LOG):
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def playing() -> bool:
    return any((p.info["name"] or "").lower() == GAME for p in psutil.process_iter(["name"]))


def finished() -> int:
    """How much is saved, counting parts of filings too."""
    return sum(f.stat().st_size for f in OUT.rglob("*.json")) if OUT.exists() else 0


def stop(process: subprocess.Popen) -> None:
    """Only the programs this run started, and only its own copy of the model. A filing in progress is done again later."""
    try:
        parent = psutil.Process(process.pid)
        family = [parent, *parent.children(recursive=True)]
    except psutil.NoSuchProcess:
        family = []
    for p in family:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    process.wait()
    if any(m.get("identifier") == turns.NAME for m in turns.loaded()):
        turns.lms("unload", turns.NAME)


def once(command: list[str], every: float = 3) -> tuple[int | None, str]:
    """(exit code, last lines). The code is None if the game opened and the run was stopped."""
    last: list[str] = []
    process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace")

    def copy():
        with open(LOG, "a", encoding="utf-8") as log:
            for line in process.stdout:
                log.write(line)
                log.flush()
                print(line, end="", flush=True)
                last[:] = [*last, line.strip()][-6:]
    reader = threading.Thread(target=copy, daemon=True)
    reader.start()
    while process.poll() is None:
        time.sleep(every)
        if playing():
            stop(process)
            return None, ""
    reader.join(10)
    return process.returncode, " / ".join(last)


def main(command: list[str] | None = None, rest: float = 60, quiet: float = QUIET) -> int:
    if not (HERE / APPROVED).exists():
        raise SystemExit("REFUSED: the held-out run hasn't been approved")
    command = command or [sys.executable, "-X", "utf8", "-u", "-m", "phase3.heldout", "run"]
    stuck = 0
    while True:
        if playing():
            note("Rocket League is open, so the run waits")
            since = time.time()
            while time.time() - since < quiet:
                if playing():
                    since = time.time()
                time.sleep(min(5, quiet or 0.01))
        before = finished()
        note(f"Starting or continuing. Saved so far: {before:,} bytes")
        code, last = once(command)
        if code is None:
            note("Paused: Rocket League opened. Saved filings are kept")
            continue
        if code == 0:
            note(f"The run is finished. {FINGERPRINT} has to be committed before any flag is judged")
            return 0
        stuck = 0 if finished() > before else stuck + 1
        note(f"Stopped with code {code}: {last[-900:]}")
        if "REFUSED" in last or stuck >= 2:
            note("Not continuing by itself. Saved filings are kept")
            return code
        time.sleep(rest)


if __name__ == "__main__":
    sys.exit(main())
