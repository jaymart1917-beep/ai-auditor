"""Runs the XBRL US Data Quality Committee (DQC) rules, unmodified, through Arelle on cached filings.

Arelle runs offline, so it never contacts the SEC. The rules' own public support files come from GitHub, FASB
and XBRL US. Rules (c) AICPA, Calcbench, Toppan Merrill, Workiva and XBRL US; their license is saved beside them.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit

import psutil
import requests

from . import xbrl
from .download import COMPANIES
from .edgar import DATA, Edgar, Filing

XULE, RULES = "30057", "v31.0.9"
TOOLS = DATA / "tools"
MAX_MEMORY, KEEP_FREE, MAX_SECONDS = 5 * 2**30, 2 * 2**30, 420
CACHE = TOOLS / "arelle-cache"
RULE_REPO = f"https://github.com/DataQualityCommittee/dqc_us_rules/raw/{RULES}"
PUBLIC_HOSTS = {"github.com", "raw.githubusercontent.com", "codeload.github.com", "xbrl.fasb.org", "www.xbrl.org"}


def _public(url: str) -> bytes:
    if urlsplit(url).hostname not in PUBLIC_HOSTS:
        raise ValueError(f"Not a public rule file: {url}")
    r = requests.get(url, headers={"User-Agent": "python-client"}, timeout=120)
    r.raise_for_status()
    return r.content


def _keep(path: Path, url: str) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(_public(url))
    return path


def setup(edgar: Edgar, years: set[int]) -> None:
    if not (TOOLS / "xule-plugin").exists():
        archive = zipfile.ZipFile(io.BytesIO(_public(f"https://github.com/xbrlus/xule/archive/refs/tags/{XULE}.zip")))
        archive.extractall(TOOLS / "unpacked")
        shutil.move(TOOLS / "unpacked" / f"xule-{XULE}" / "plugin", TOOLS / "xule-plugin")
    _keep(TOOLS / "rules" / "DQC-License.md", f"{RULE_REPO}/License.md")
    for y in years:
        _keep(TOOLS / "rules" / f"dqc-us-{y}.zip", f"{RULE_REPO}/dqc_us_rules/dqc-us-{y}-V31-ruleset.zip")
        for name in ("us-gaap", "srt"):
            _keep(TOOLS / "packages" / f"{name}-{y}.zip", f"https://xbrl.fasb.org/{name}/{y}/{name}-{y}.zip")
    for (url,) in edgar.db.execute("SELECT url FROM cache WHERE url LIKE 'https://xbrl.sec.gov/%'").fetchall():
        path = CACHE / url.replace("://", "/")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(edgar.get(url))


def unpack(edgar: Edgar, filing: Filing) -> tuple[Path, int]:
    """Copy one filing's data files where Arelle can read them. Returns the data file and its taxonomy year."""
    folder = TOOLS / "work" / filing.accession
    folder.mkdir(parents=True, exist_ok=True)
    names = [n for n in edgar.filing_files(filing) if re.search(r"(\.xsd|_(cal|def|lab|pre|htm)\.xml)$", n)]
    for n in names:
        (folder / n).write_bytes(edgar.get(filing.base_url + n))
    schema = next(folder.glob("*.xsd")).read_text(encoding="utf-8")
    return next(folder.glob("*_htm.xml")), int(re.search(r"us-gaap/(20\d\d)", schema).group(1))


class CouldNotRun(Exception):
    pass


class LowMemory(CouldNotRun):
    """Other programs left too little memory. That says nothing about the filing, so it can be run again."""


def missing_sec_files(year: int) -> list[str]:
    """SEC files the FASB taxonomy needs that aren't downloaded. Without them, Arelle reloads everything for
    every rule until memory runs out."""
    found = set()
    with zipfile.ZipFile(TOOLS / "packages" / f"us-gaap-{year}.zip") as package:
        for name in package.namelist():
            if name.endswith(".xsd") or "-pre-" in name:
                found |= set(re.findall(rf"https?://xbrl\.sec\.gov/[^\"'#\s<>]+-{year}\.xsd", package.read(name).decode("utf-8")))
    return sorted(u for u in found if not (CACHE / u.replace("://", "/")).exists())


def _engine(command: list[str], screen: Path) -> None:
    """Run Arelle, stopping it if it uses too much memory or time."""
    started = time.time()
    with open(screen, "wb") as out:
        # Some rules import helpers that ship beside the plug-in.
        env = os.environ | {"PYTHONPATH": str(TOOLS / "xule-plugin")}
        process = psutil.Popen(command, stdout=out, stderr=subprocess.STDOUT, env=env)
    why, kind = "", CouldNotRun
    while process.poll() is None:
        time.sleep(1)
        try:
            family = [process, *process.children(recursive=True)]
            used = sum(p.memory_info().rss for p in family)
        except psutil.NoSuchProcess:
            continue
        if used > MAX_MEMORY or psutil.virtual_memory().available < KEEP_FREE:
            why = f"Stopped at {used / 2**30:.1f} GB to protect the computer's memory"
            kind = CouldNotRun if used > MAX_MEMORY else LowMemory
        elif time.time() - started > MAX_SECONDS:
            why = f"Stopped after {MAX_SECONDS} seconds"
        if why:
            for p in reversed(family):
                try:
                    p.kill()
                except psutil.NoSuchProcess:
                    pass
            raise kind(why)


def run(instance: Path, year: int, only: str = "") -> tuple[list[dict], list[str]]:
    """Returns the rules' findings, and any rule that couldn't run. `only` limits it to rules whose name matches."""
    if not (TOOLS / "rules" / f"dqc-us-{year}.zip").exists():
        raise CouldNotRun(f"This version of the DQC rules has no {year} edition")
    if lost := missing_sec_files(year):
        raise CouldNotRun("These SEC reference files haven't been downloaded: " + ", ".join(lost))
    log = instance.parent / "log.xml"
    command = [str(Path(sys.executable).parent / "arelleCmdLine"), "--file", str(instance),
               "--plugins", str(TOOLS / "xule-plugin" / "xule"),
               "--packages", "|".join(str(TOOLS / "packages" / f"{n}-{year}.zip") for n in ("us-gaap", "srt")),
               "--cacheDirectory", str(CACHE), "--internetConnectivity", "offline", "--xule-run",
               "--xule-rule-set", str(TOOLS / "rules" / f"dqc-us-{year}.zip"), "--logFile", str(log),
               *(["--xule-run-only-pattern", only] if only else [])]
    for _ in range(5):
        log.unlink(missing_ok=True)
        _engine(command, instance.parent / "screen.txt")
        text = log.read_text(encoding="utf-8")
        wanted = {f"{m[0]}://" + re.sub(r"\\+", "/", m[1]) for m in re.findall(
            r"arelle-cache[\\/]+(https?)[\\/]+([^'\"<>]+?\.(?:csv|xsd|xml|json))", text)}
        wanted |= set(re.findall(r"Could not load file from local filesystem[^<]*?file: (https?://[^\s<]+)", text))
        wanted = {u for u in wanted if urlsplit(u).hostname in PUBLIC_HOSTS}
        if not wanted:
            break
        for url in wanted:  # another run may have just saved it, so run again either way
            _keep(CACHE / url.replace("://", "/"), url)
    findings, failed = [], []
    for entry in xbrl.parse_xml(text.encode()).iter("entry"):
        code, message = entry.get("code"), " ".join((entry.findtext("message") or "").split())
        if code.startswith("DQC"):
            findings.append({"rule": code, "level": entry.get("level"), "message": message})
        elif entry.get("level") == "error":
            failed.append(message)
    return findings, failed


def main(tickers: list[str]) -> int:
    edgar = Edgar(offline=True)
    results = DATA / "dqc.json"
    out = json.loads(results.read_text(encoding="utf-8")) if results.exists() else {}
    jobs = {t: unpack(edgar, edgar.annual_reports(t, 1)[0]) for t in tickers or COMPANIES}
    setup(edgar, {year for _, year in jobs.values()})

    def one(ticker):
        try:
            return ticker, run(*jobs[ticker]), ""
        except CouldNotRun as e:
            return ticker, None, str(e)

    with ThreadPoolExecutor(2) as pool:  # each run needs about 3 GB
        for done in as_completed([pool.submit(one, t) for t in jobs]):
            ticker, result, why = done.result()
            out[ticker] = {"rules": f"{RULES} ({jobs[ticker][1]})"}
            if why:
                out[ticker]["could_not_run"] = why
                print(f"{ticker}: COULDN'T RUN. {why}", flush=True)
            else:
                findings, failed = result
                out[ticker] |= {"findings": findings, "rules_that_failed": failed}
                print(f"{ticker}: {len(findings)} findings, {len(failed)} rules couldn't run", flush=True)
                for f in findings:
                    print(f"    {f['rule']} {f['level']}: {f['message'][:420]}")
                for f in failed[:4]:
                    print(f"    FAILED {f[:200]}")
            results.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
