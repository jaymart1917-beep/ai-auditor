"""What the app remembers on this PC: the color theme and the companies checked before. Never the contact email."""
from __future__ import annotations

import json
import threading
from pathlib import Path

THEMES = ("dark", "light")
KEEP = 6  # companies in the "recently checked" list


class Store:
    def __init__(self, path: Path | None = None):
        self.path, self.lock = path, threading.Lock()  # without a path, everything is forgotten when the app closes
        self.theme, self.recent = THEMES[0], []
        try:
            saved = json.loads(path.read_text(encoding="utf-8")) if path else {}
            if saved.get("theme") in THEMES:
                self.theme = saved["theme"]
            self.recent = [{"ticker": str(r["ticker"]), "company": str(r["company"]), "period": str(r["period"]), "result": str(r["result"]), "look": bool(r["look"])}
                           for r in saved.get("recent", [])][:KEEP]
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            pass  # missing or damaged: start fresh

    def _save(self) -> None:
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps({"theme": self.theme, "recent": self.recent}, indent=1), encoding="utf-8")
            except OSError:
                pass  # the app works the same without it

    def set_theme(self, theme: str) -> bool:
        if theme not in THEMES:
            return False
        with self.lock:
            self.theme = theme
            self._save()
        return True

    def add(self, entry: dict) -> None:
        with self.lock:
            self.recent = [entry, *(r for r in self.recent if r["ticker"] != entry["ticker"])][:KEEP]
            self._save()

    def clear(self) -> None:
        with self.lock:
            self.recent = []
            self._save()
