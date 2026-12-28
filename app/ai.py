"""The AI on this PC, for optional explanations. It only runs when the reader asks for it.

The model is held by a small helper program. If the app's window is closed halfway, the helper sees that and still unloads the
model. explain.model loads it, unless another program already has a model loaded.
"""
from __future__ import annotations

import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import requests

from auditor.edgar import ROOT


class Unavailable(Exception):
    """Why the AI can't be used right now, in words for the reader."""


@contextmanager
def model(command: list[str] | None = None):
    """Loads the model and gives a function that answers one prompt."""
    command = command or [str(Path(sys.executable).with_name("python.exe" if sys.platform == "win32" else "python")), "-m", "app.ai"]
    try:
        helper = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        raise Unavailable("The AI's helper program couldn't be started") from None

    def reply() -> dict:
        line = helper.stdout.readline()
        found = json.loads(line) if line.strip() else {"problem": "The AI stopped without an answer"}
        if "problem" in found:
            raise Unavailable(found["problem"])
        return found

    def ask(prompt: str) -> str:
        try:
            helper.stdin.write(json.dumps(prompt) + "\n")
            helper.stdin.flush()
        except OSError:
            raise Unavailable("The AI stopped") from None
        return reply()["answer"]

    try:
        reply()  # says when the model is loaded
        yield ask
    finally:
        try:
            helper.stdin.close()  # tells the helper to unload the model and end
        except OSError:
            pass


def helper() -> None:
    def say(**what):
        print(json.dumps(what), flush=True)

    from explain.model import local_model
    from phase3 import turns
    try:
        with local_model() as ask:
            say(ready=True)
            for line in sys.stdin:
                say(answer=ask(json.loads(line)))
    except turns.Yield as e:
        say(problem=str(e))
    except requests.RequestException:
        say(problem="The AI didn't answer")
    except Exception as e:
        say(problem=f"The AI couldn't be started ({type(e).__name__})")


if __name__ == "__main__":
    helper()
