"""check/replay.py must show the model the pictures it was shown then."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check"))

import replay  # noqa: E402

CALL = "2026-12-24 20:15:36.643"


def saved(folder: Path, seq: int, label: str, when: str) -> None:
    Image.new("RGB", (1920, 1080), (seq % 256, 90, 120)).save(folder / f"seq_{seq:04d}_{label}_{when}.jpg")


def asked(pictures: int, last: int) -> dict[str, object]:
    return {"asked": "[picture]\n" * pictures + "what now?", "picture": last, "ts": CALL, "n": 7}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    saved(tmp_path, 120, "after_step_1", "20261224_201530_774")
    for seq in range(121, 128):
        saved(tmp_path, seq, "live_step_3", f"20261224_2015{seq - 91}_112")
    saved(tmp_path, 127, "clicked", "20261225_152259_106")  # a later session counted from the beginning again
    return tmp_path


def test_several_pictures_are_the_ones_the_program_picked_and_all_but_the_last_are_small(folder: Path) -> None:
    shown = replay.frames_of(asked(5, 127), folder)
    assert [f.seq for f in shown] == [121, 123, 124, 125, 127]
    assert [f.width for f in shown] == [640, 640, 640, 640, 1920]


def test_a_picture_of_another_day_with_the_same_number_is_not_taken(folder: Path) -> None:
    (only,) = replay.frames_of(asked(1, 127), folder)
    assert "20261224" in str(only.saved_path)


def test_no_picture_and_a_group_that_does_not_fit(folder: Path) -> None:
    assert replay.frames_of(asked(0, 127), folder) == []
    with pytest.raises(SystemExit, match="call 7"):
        replay.frames_of(asked(3, 120), folder)
