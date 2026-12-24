import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "night" / "hard"))
import file_box

BENCH = r"C:\work\bench\task"


@pytest.mark.parametrize("kind,keys,element,ok", [
    ("key", ("enter",), None, False), ("key", ("alt", "s"), None, False), ("key", ("alt", "o"), None, False),
    ("key", ("space",), "保存(S)", False), ("left_click", (), "保存(S)", False),
    ("key", ("esc",), None, True), ("key", ("space",), "取消", True), ("left_click", (), "取消", True)])
def test_the_users_folder_is_closed(monkeypatch, kind, keys, element, ok):
    monkeypatch.setattr(file_box, "read", lambda h: (r"C:\Users\me\Documents", "a.xlsx"))
    assert (file_box.refuses(1, kind, keys, element, BENCH) is None) == ok


def test_the_folder_of_the_task_is_open(monkeypatch):
    monkeypatch.setattr(file_box, "read", lambda h: (BENCH, "a.xlsx"))
    assert file_box.refuses(1, "key", ("alt", "s"), None, BENCH) is None
