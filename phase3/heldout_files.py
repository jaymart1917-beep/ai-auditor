"""The only reader that opens held-out filings, and only after the project owner's approval."""
from __future__ import annotations

import re

from auditor.edgar import Edgar

from . import heldout


class HeldOutOnly(Edgar):
    """The saved files, with every filing outside the held-out set locked. It can't be built before the approval file exists."""

    def __init__(self):
        file = heldout.HERE / heldout.APPROVED
        if not file.exists() or heldout.read(file).get("approved") is not True:
            raise SystemExit("STOPPED: the held-out set is closed. The project owner hasn't approved the run")
        super().__init__(offline=True)
        self.allowed = {x["accession"].replace("-", "") for c in heldout.companies("held-out") for x in c.values()
                        if isinstance(x, dict) and "accession" in x}

    def get(self, url, max_age=None):
        found = re.search(r"/Archives/edgar/data/\d+/(\d{18})/", url)
        if found and found[1] not in self.allowed:
            raise SystemExit(f"STOPPED: this filing isn't in the held-out set: {url}")
        return super().get(url, max_age)
