"""Opens the app: python -m app [--offline] [--no-window]"""
from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
import webbrowser
from pathlib import Path


def edge() -> Path | None:
    places = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    found = (Path(p) / "Microsoft" / "Edge" / "Application" / "msedge.exe" for p in places if p)
    return next((p for p in found if p.exists()), None)


def open_window(address: str) -> bool:
    """A plain window without tabs or an address bar if Edge is here, otherwise the usual browser."""
    program = edge()
    if program:
        try:
            subprocess.Popen([str(program), f"--app={address}", "--window-size=1100,900"])
            return True
        except OSError:
            pass
    return webbrowser.open(address)


def tell(text: str) -> None:
    """The double-click start has no console, so a problem needs its own small window."""
    if sys.stdout is None and sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, text, "AI Auditor", 0x30)
    else:
        print(text)


def main(args: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app")
    ap.add_argument("--offline", action="store_true", help="use only the ten saved companies")
    ap.add_argument("--no-window", action="store_true", help="print the address and keep running until Ctrl+C")
    choice = ap.parse_args(args)
    try:
        from .server import Server  # here, so that a missing package is reported too
        from auditor.edgar import DATA
        server = Server(offline=choice.offline, store=DATA / "app.json")
    except ImportError as e:
        tell(f"AI Auditor couldn't start, because a part it needs is missing ({e.name}).")
        return 1
    except OSError:
        tell("AI Auditor couldn't start, because Windows didn't let it open a local address.")
        return 1
    if choice.no_window:
        print(server.address, flush=True)
    elif open_window(server.address):
        server.end_with_window()
    else:
        tell("AI Auditor couldn't open a window. No web browser was found.")
        return 1
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
