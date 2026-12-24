import subprocess
import sys
from types import SimpleNamespace

import pytest

import bench_guard as guard

SLEEP = [sys.executable, "-c", "import time; time.sleep(30)"]
NAME = "python.exe"


@pytest.fixture
def child():
    p = subprocess.Popen(SLEEP)
    yield p
    p.kill()


class Doc:
    def __init__(self, path=""):
        self.Path, self.closed = path, False

    def SaveAs2(self, path):
        with open(path, "w") as f:
            f.write("text")
        self.copy = path

    def Close(self, save):
        assert not save and self.copy
        self.closed = True


class App:
    def __init__(self, *docs):
        self.all, self.quit = docs, False

    @property
    def Documents(self):
        return [d for d in self.all if not d.closed]

    def Quit(self):
        self.quit = True


@pytest.fixture
def word_runs(monkeypatch):
    monkeypatch.setattr(guard, "running", lambda names=(): frozenset({(7, 1.0)}) if "winword.exe" in names else frozenset())


def test_only_programs_started_during_the_run_are_ended(child):
    before = guard.running([NAME])
    late = subprocess.Popen(SLEEP)
    try:
        ended = guard.end_new(NAME, before, lambda: False)
        assert late.pid in ended and child.pid not in ended and child.poll() is None
    finally:
        late.kill()


def test_nothing_is_ended_once_the_run_is_halted(child):
    assert guard.end_new(NAME, frozenset(), lambda: True) == []
    assert child.poll() is None


def test_unsaved_test_documents_are_closed(word_runs, tmp_path):
    app = App(Doc())
    assert guard.close_office(frozenset(), lambda: False, lambda _: app, tmp_path) == [] and app.quit
    assert len(list(tmp_path.glob("*.docx"))) == 1   # its content is kept


def test_a_document_that_cannot_be_saved_stays_open(word_runs, tmp_path):
    doc = Doc()
    doc.SaveAs2 = lambda path: None
    app = App(doc)
    assert guard.close_office(frozenset(), lambda: False, lambda _: app, tmp_path) == ["winword.exe: OSError"]
    assert not doc.closed and not app.quit


def test_notepad_is_asked_and_never_ended(child):
    asked = []
    known = guard.running([NAME]) - {(p, t) for p, t in guard.running([NAME]) if p == child.pid}
    assert guard.close_windows(NAME, known, lambda: False, asked.append, wait=0.3) == [f"{NAME}: did not close"]
    assert child.pid in asked and child.poll() is None


def test_a_document_with_a_file_behind_it_stays_open_and_so_does_the_app(word_runs, tmp_path):
    mine, theirs = Doc(), Doc(r"C:\Users\x\Documents")
    app = App(mine, theirs)
    assert guard.close_office(frozenset(), lambda: False, lambda _: app, tmp_path)
    assert mine.closed and not theirs.closed and not app.quit


def test_word_that_was_open_before_the_run_is_not_even_asked(word_runs, tmp_path):
    left = guard.close_office(frozenset({(7, 1.0)}), lambda: False, lambda _: pytest.fail("connected"), tmp_path)
    assert left == ["winword.exe: was open before the run"]


def test_a_halted_run_leaves_every_window(word_runs, tmp_path):
    app = App(Doc())
    guard.close_office(frozenset(), lambda: True, lambda _: app, tmp_path)
    assert app.Documents and not app.quit


def test_no_request_goes_out_after_the_person_is_back(monkeypatch):
    import miniskydive_bench as mb
    monkeypatch.setattr(mb, "PersonWatch", lambda: SimpleNamespace(start=lambda: SimpleNamespace(back=lambda: True)))
    monkeypatch.setattr(mb.requests, "post", lambda *a, **k: pytest.fail("a request went out"))
    dog = mb.Watchdog()
    with pytest.raises(guard.Halted):
        mb.submit("click", True, dog)
    assert "halted" in mb.quiet("click", dog, 5)["error"]


def test_the_watchdog_keeps_stopping_a_task_that_goes_on(monkeypatch):
    import time
    import miniskydive_bench as mb
    monkeypatch.setattr(mb, "PersonWatch", lambda: SimpleNamespace(start=lambda: SimpleNamespace(back=lambda: True)))
    stops = []
    monkeypatch.setattr(mb.requests, "post", lambda url, **k: stops.append(url))
    mb.Watchdog().start()
    time.sleep(0.6)
    assert len(stops) >= 3 and all(s.endswith("/v1/control/stop") for s in stops)
