import sys
import zipfile

import pytest

from auditor import dqc
from auditor.download import reference_years, taxonomy_seeds


def test_reference_years_come_from_the_filings():
    urls = {"https://xbrl.sec.gov/dei/2026/dei-2026.xsd", "https://xbrl.sec.gov/ecd/2024/ecd-2024.xsd"}
    assert reference_years(urls) == {2024, 2026}
    assert "https://xbrl.sec.gov/stpr/2026/stpr-2026.xsd" in taxonomy_seeds(2026)


@pytest.fixture
def tools(tmp_path, monkeypatch):
    monkeypatch.setattr(dqc, "TOOLS", tmp_path)
    monkeypatch.setattr(dqc, "CACHE", tmp_path / "cache")
    (tmp_path / "packages").mkdir()
    with zipfile.ZipFile(tmp_path / "packages" / "us-gaap-2026.zip", "w") as z:
        z.writestr("elts/us-gaap-2026.xsd", '<a schemaLocation="https://xbrl.sec.gov/stpr/2026/stpr-2026.xsd"/>')
    (tmp_path / "rules").mkdir(exist_ok=True)
    (tmp_path / "rules" / "dqc-us-2026.zip").write_bytes(b"")
    return tmp_path


def test_missing_sec_file_stops_before_the_engine_starts(tools, monkeypatch):
    monkeypatch.setattr(dqc, "_engine", lambda *a: pytest.fail("the engine must not start"))
    with pytest.raises(dqc.CouldNotRun, match="stpr-2026.xsd"):
        dqc.run(tools / "x_htm.xml", 2026)
    have = tools / "cache" / "https" / "xbrl.sec.gov" / "stpr" / "2026" / "stpr-2026.xsd"
    have.parent.mkdir(parents=True)
    have.write_text("<x/>")
    assert dqc.missing_sec_files(2026) == []


@pytest.mark.parametrize("limit, value, reason", [("MAX_MEMORY", 1, "memory"), ("MAX_SECONDS", 0, "seconds")])
def test_runaway_engine_is_stopped(tmp_path, monkeypatch, limit, value, reason):
    monkeypatch.setattr(dqc, "KEEP_FREE", 0)
    monkeypatch.setattr(dqc, limit, value)
    with pytest.raises(dqc.CouldNotRun, match=reason):
        dqc._engine([sys.executable, "-c", "import time; time.sleep(30)"], tmp_path / "screen.txt")


def test_rule_files_never_come_from_the_sec():
    with pytest.raises(ValueError):
        dqc._public("https://xbrl.sec.gov/stpr/2026/stpr-2026.xsd")
