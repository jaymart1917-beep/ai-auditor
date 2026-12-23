"""Takes turns on this PC. The daily forecast, the AI test and DQC never run at the same time.

It only reads the forecast's schedule. It never starts, stops or changes it.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import psutil

FORECAST = r"\AI Forecaster Daily"
MODEL, NAME, CONTEXT = "qwen/qwen3-8b", "ai-auditor-test", 16384
STOP_FROM, STOP_UNTIL = (8, 30), (9, 30)  # the forecast starts at 9:00 AM, so everything here is finished before that


class Yield(Exception):
    """The forecast needs the PC, so stop here. Finished work is saved."""


def _run(command: list[str], limit: int = 60) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=limit, stdin=subprocess.DEVNULL,
                          encoding="utf-8", errors="replace").stdout


def forecast_running() -> bool:
    if os.name != "nt":
        return False
    text = _run(["schtasks", "/query", "/tn", FORECAST, "/fo", "LIST"])
    if "Status:" not in text:
        raise Yield("The forecast's schedule couldn't be read, so nothing was started")
    return "Running" in text


def forecaster_in_use() -> bool:
    """Any program running from the forecaster's folder, such as its app or a speed test, may be using the model."""
    for p in psutil.process_iter(["exe", "cmdline"]):
        words = [p.info["exe"] or "", *(p.info["cmdline"] or [])[:2]]
        if any("/scripts/ai-forecaster/" in w.replace("\\", "/").lower() for w in words):
            return True
    return False


def near_nine(now: datetime | None = None) -> bool:
    now = now or datetime.now()
    return STOP_FROM <= (now.hour, now.minute) < STOP_UNTIL


def check() -> None:
    if near_nine() or forecast_running() or forecaster_in_use():
        raise Yield("The forecaster is running or about to start")


def lms(*args: str, limit: int = 180) -> str:
    tool = shutil.which("lms") or str(Path.home() / ".lmstudio" / "bin" / "lms.exe")
    return _run([tool, *args], limit)


def model_server_running() -> bool:
    """A model can also be served without LM Studio's list showing it."""
    return any("llama-server" in (p.info["name"] or "").lower() for p in psutil.process_iter(["name"]))


def engine() -> str:
    """The engine LM Studio uses, because speed depends on it."""
    return " ".join(w.split()[0] for w in lms("runtime", "ls").splitlines() if "✓" in w) or "unknown"


def loaded() -> list[dict]:
    text = lms("ps", "--json")
    return json.loads(text[text.index("["):]) if "[" in text else []


def wait(minutes: int) -> None:
    """Wait until the forecast has ended and no model is loaded."""
    end = time.time() + minutes * 60
    quiet = 0
    while quiet < 3:  # quiet for three checks in a row, so a short gap in the forecast isn't mistaken for its end
        if time.time() > end:
            raise Yield(f"Still busy after {minutes} minutes")
        quiet = quiet + 1 if not near_nine() and not forecast_running() and not forecaster_in_use() and not model_server_running() and not loaded() else 0
        time.sleep(40)


@contextmanager
def model():
    """Load the model for this test and unload only that copy afterwards."""
    check()
    if loaded():
        raise Yield("Another program has a model loaded")
    lms("load", MODEL, "--identifier", NAME, "--context-length", str(CONTEXT), "--gpu", "max", "--ttl", "1800", "-y", limit=300)
    if NAME not in {m.get("identifier") for m in loaded()}:
        raise Yield("The model didn't load")
    try:
        yield NAME
    finally:
        lms("unload", NAME)
