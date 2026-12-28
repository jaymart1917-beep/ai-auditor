"""The local model in LM Studio, for explanations. It never runs beside another program's model.

phase3/turns.py still checks for the deleted AI Forecaster, so its check() and model() aren't used here. That file stays as it is,
because it is part of the finished tests' fingerprints.

    with local_model() as ask:
        explain_report(report, last_year, results, ask)
"""
from __future__ import annotations

from contextlib import contextmanager

import requests

from phase3 import turns

URL = "http://localhost:1234/v1/chat/completions"
ANSWER = 300  # tokens. The answer is a couple of numbers and a sentence or two
SCHEMA = {"type": "json_schema", "json_schema": {"name": "reason", "strict": True, "schema": {
    "type": "object", "required": ["passages", "reason"], "additionalProperties": False,
    "properties": {"passages": {"type": "array", "items": {"type": "integer"}}, "reason": {"type": "string"}}}}}


def quick(name: str, prompt: str) -> str:
    """One short answer without the thinking mode, which hit its limit in every Phase 3 run."""
    r = requests.post(URL, timeout=300, json={
        "model": name, "temperature": 0, "seed": 1, "max_tokens": ANSWER, "response_format": SCHEMA,
        "messages": [{"role": "user", "content": prompt + " /no_think"}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"].get("content") or ""


@contextmanager
def local_model():
    """Loads our own copy of the model, and unloads only that copy afterwards. Raises turns.Yield if another program has a model loaded."""
    if turns.loaded():
        raise turns.Yield("Another program has a model loaded")
    with turns.server(), contextmanager(turns._model)() as name:
        yield lambda prompt: quick(name, prompt)
