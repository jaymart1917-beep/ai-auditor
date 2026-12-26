"""The supervisor: it continues after a crash, writes down what happened, and gives up when nothing moves."""
import sys

import pytest

from phase3 import heldout, heldout_watch as watch


@pytest.fixture
def place(tmp_path, monkeypatch):
    for name, value in (("OUT", tmp_path / "out"), ("LOG", tmp_path / "log.txt"), ("EVENTS", tmp_path / "events.txt"), ("HERE", tmp_path)):
        monkeypatch.setattr(watch, name, value)
    monkeypatch.setattr(watch, "playing", lambda: False)
    (tmp_path / "out").mkdir()
    (tmp_path / heldout.APPROVED).write_text("{}")
    return tmp_path


def program(place, text):
    file = place / "run.py"
    file.write_text(f"import sys, pathlib\nout = pathlib.Path({str(place / 'out')!r})\nn = len(list(out.glob('*.json')))\n{text}")
    return [sys.executable, str(file)]


def test_it_continues_after_crashes_and_writes_them_down(place):
    assert watch.main(program(place, "(out / f'{n}.json').write_text('x')\nprint('filing', n)\nif n < 3: raise MemoryError('full')"), rest=0) == 0
    events = (place / "events.txt").read_text()
    assert events.count("Stopped with code 1") == 3 and "MemoryError: full" in events and "The run is finished" in events
    assert "filing 3" in (place / "log.txt").read_text()


def test_it_gives_up_when_nothing_new_is_saved(place):
    assert watch.main(program(place, "sys.exit('broken')"), rest=0) == 1
    assert (place / "events.txt").read_text().count("Starting or continuing") == 2


def test_a_refusal_is_never_tried_again(place):
    assert watch.main(program(place, "sys.exit('REFUSED: changed since the approval')"), rest=0) == 1
    assert (place / "events.txt").read_text().count("Starting or continuing") == 1


def test_the_game_pauses_it(place, monkeypatch):
    open_ = iter([False, True, False])
    monkeypatch.setattr(watch, "playing", lambda: next(open_, False))
    monkeypatch.setattr(watch, "stop", lambda p: (p.kill(), p.wait()))
    real = watch.once
    monkeypatch.setattr(watch, "once", lambda command: real(command, every=0.05))
    code = watch.main(program(place, "import time\n(out / f'{n}.json').write_text('x')\ntime.sleep(0 if n else 30)"), rest=0, quiet=0)
    assert code == 0 and "Paused: Rocket League opened" in (place / "events.txt").read_text()


def test_it_needs_the_approval(place):
    (place / heldout.APPROVED).unlink()
    with pytest.raises(SystemExit, match="hasn't been approved"):
        watch.main(program(place, ""))
