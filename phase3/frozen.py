"""Runs the frozen versions of the checks exactly as they were tagged, whatever the working copy says.

    python -m phase3.frozen        reruns checks-v1, v2 and v3 on the tuning set and compares with their saved results

checks-v3 is the main version. checks-v1 and checks-v2 are scored beside it in the same held-out run.
"""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import tarfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER, LOCK = ROOT / "data" / "phase3" / "frozen", Path(__file__).with_name("frozen.json")
VERSIONS = ("checks-v1", "checks-v2", "checks-v3")  # the last one is the main version
HOME = "ROOT = Path(__file__).resolve().parent.parent"


def tagged(tag: str) -> dict[str, bytes]:
    """The auditor's files at a tag."""
    packed = subprocess.run(["git", "archive", "--format=tar", tag, "auditor"], cwd=ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(packed)) as t:
        return {m.name: t.extractfile(m).read().replace(b"\r\n", b"\n") for m in t.getmembers() if m.isfile()}


def digest(files: dict[str, bytes]) -> str:
    return hashlib.sha256(b"".join(k.encode() + b"\0" + files[k] + b"\0" for k in sorted(files))).hexdigest()


def prepare(tag: str) -> Path:
    """A copy of the tagged files. Only the line that finds the data folder differs. Stops if a tag was moved."""
    files = tagged(tag)
    if json.loads(LOCK.read_text(encoding="utf-8"))[tag] != digest(files):
        raise SystemExit(f"STOPPED: {tag} isn't the version that was frozen")
    for name, body in files.items():
        if name == "auditor/edgar.py":
            if body.count(HOME.encode()) != 1:
                raise SystemExit("STOPPED: the data folder's line wasn't found")
            body = body.replace(HOME.encode(), f"ROOT = Path({str(ROOT)!r})".encode())
        path = FOLDER / tag / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return FOLDER / tag


def use(tag: str) -> None:
    """Load the tagged checks in this process before anything else can load the working copy's. Every helper process needs this too."""
    sys.path.insert(0, str(FOLDER / tag))
    from auditor import checks, edgar, passages, statements, xbrl
    for module in (checks, edgar, passages, statements, xbrl):
        if Path(module.__file__).resolve().parent != (FOLDER / tag / "auditor").resolve():
            raise SystemExit(f"STOPPED: {module.__name__} isn't the {tag} version")


def rerun(tag: str) -> None:
    """In its own process: use the tagged checks for the tuning set and compare with the saved results."""
    use(tag)
    from . import tune
    saved = {(r["set"], r["company"]): r for r in json.loads((tune.OUT / f"{tag}.json").read_text(encoding="utf-8"))["rows"]}
    with ProcessPoolExecutor(2, initializer=use, initargs=(tag,)) as pool:
        rows = list(pool.map(tune.one, [(c, False) for c in tune.tuning()]))
    rows = json.loads(json.dumps(rows))
    differ = [r["company"] for r in rows if any(r.get(k) != saved[r["set"], r["company"]].get(k) for k in ("results", "plants", "error"))]
    print(f"{tag}: {len(rows)} filings rerun, {len(differ)} differ from the saved results {differ[:5]}", flush=True)
    sys.exit(bool(differ))


def main() -> int:
    if sys.argv[1:]:
        rerun(sys.argv[1])
    for tag in VERSIONS:
        prepare(tag)
    running = [subprocess.Popen([sys.executable, "-X", "utf8", "-m", "phase3.frozen", tag], cwd=ROOT) for tag in VERSIONS]
    return max(p.wait() for p in running)


if __name__ == "__main__":
    sys.exit(main())
