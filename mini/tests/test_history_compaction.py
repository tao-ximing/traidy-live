"""Making room in the history: old pictures become small ones, and only when the history is cut anyway."""
from __future__ import annotations

import io

from PIL import Image

from skydive_agent.config import ContextConfig
from skydive_agent.context.memory import SharedKVCacheMemory32K
from skydive_agent.types import ScreenFrame


def screen(seq: int, width: int = 1920, height: int = 804) -> ScreenFrame:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (seq * 7 % 256, 90, 120)).save(buf, "JPEG")
    return ScreenFrame(jpeg_bytes=buf.getvalue(), width=width, height=height, seq=seq, saved_path=f"frames/{seq}.jpg")


def memory(**given: float) -> SharedKVCacheMemory32K:
    cfg = {"max_tokens": 40000, "reserve_output_tokens": 4000, "rollover_idle_ratio": 0.5, "evict_target_ratio": 0.4, "old_picture_edge": 448, "full_pictures": 2, **given}
    return SharedKVCacheMemory32K("system", ContextConfig(**cfg))  # type: ignore[arg-type]


def filled(mem: SharedKVCacheMemory32K, turns: int) -> list[bool]:
    cuts = []
    for i in range(1, turns + 1):
        cuts.append(mem.append_user(f"step {i}", frame=screen(i)))
        mem.append_assistant(f"click {i} {i}")
    return cuts


def sizes(mem: SharedKVCacheMemory32K) -> list[tuple[int, int, int]]:
    return [(f.seq, f.width, f.height) for t in mem._turns for f in t.all_frames()]


def test_nothing_changes_until_the_history_is_cut() -> None:
    mem = memory()
    assert not any(filled(mem, 10))
    assert {s[1:] for s in sizes(mem)} == {(1920, 804)}
    assert mem.prefix_epoch == 0


def test_in_the_pause_old_pictures_become_small_and_the_last_two_stay() -> None:
    mem = memory()
    filled(mem, 14)
    before = mem.stats()["estimated_tokens"]
    assert mem.should_idle_rollover() and mem.rollover_for_prefill()
    assert [s[1:] for s in sizes(mem)] == [(448, 188)] * 12 + [(1920, 804)] * 2
    assert mem.needs_prefill and mem.prefix_epoch == 1
    assert mem.stats()["evicted_turns"] == 0  # the words and answers all still stand
    assert mem.stats()["estimated_tokens"] < before / 3


def test_a_small_picture_is_a_real_smaller_picture_of_the_same_screen() -> None:
    mem = memory()
    filled(mem, 14)
    mem.rollover_for_prefill()
    old = mem._turns[0].frame
    assert old is not None and old.seq == 1 and old.saved_path == "frames/1.jpg"
    with Image.open(io.BytesIO(old.jpeg_bytes)) as im:
        assert im.size == (448, 188)
    assert old.estimate_image_tokens() < 200


def test_made_small_once_a_picture_is_not_touched_again() -> None:
    mem = memory()
    filled(mem, 14)
    mem.rollover_for_prefill()
    first = mem._turns[0].frame
    for i in range(15, 30):
        mem.append_user(f"step {i}", frame=screen(i))
        mem.append_assistant("done")
    mem.rollover_for_prefill()
    assert mem._turns[0].frame is first


def test_when_the_window_is_full_in_the_middle_of_a_task_the_new_picture_stays_whole() -> None:
    mem = memory()
    cuts = filled(mem, 25)
    assert any(cuts)
    assert sizes(mem)[-1] == (25, 1920, 804)
    assert mem.stats()["estimated_tokens"] <= mem.input_budget


def test_words_are_dropped_only_when_small_pictures_are_not_enough() -> None:
    mem = memory(evict_target_ratio=0.1)
    filled(mem, 14)
    mem.rollover_for_prefill()
    stats = mem.stats()
    assert stats["evicted_turns"] > 0 and stats["has_compaction_summary"]
    assert [m["role"] for m in mem.messages()][1::2] == ["user"] * (len(mem._turns) // 2)


def test_without_the_setting_pictures_are_dropped_with_their_turns_as_before() -> None:
    mem = memory(old_picture_edge=0)
    filled(mem, 14)
    mem.rollover_for_prefill()
    assert {s[1:] for s in sizes(mem)} == {(1920, 804)}
    assert mem.stats()["evicted_turns"] > 0


def test_a_picture_that_cannot_be_read_stays_as_it_is() -> None:
    mem = memory()
    mem.append_user("step 0", frame=ScreenFrame(jpeg_bytes=b"no picture", width=1920, height=804, seq=0))
    mem.append_assistant("click 1 1")
    filled(mem, 14)
    assert mem.rollover_for_prefill()
    assert mem._turns[0].frame is not None and mem._turns[0].frame.jpeg_bytes == b"no picture"


def test_the_summary_of_dropped_turns_survives_a_cut_that_only_makes_pictures_small() -> None:
    mem = memory(evict_target_ratio=0.1)
    filled(mem, 14)
    mem.rollover_for_prefill()
    summary = mem._turns[0].text
    mem.cfg.evict_target_ratio = 0.9
    filled(mem, 12)
    assert mem.rollover_for_prefill()
    assert mem._turns[0].text == summary


def test_a_picture_that_saves_nothing_stays_as_it_is() -> None:
    """Otherwise the history would change, and be read anew, without anyone being told."""
    mem = memory(rollover_idle_ratio=0.0, evict_target_ratio=0.9, old_picture_edge=600, full_pictures=1)
    mem.append_user("two pictures", frame=screen(1, 640, 360), extra_frames=[screen(2, 640, 360)])
    before = mem.messages()
    assert not mem.rollover_for_prefill()
    assert mem.messages() == before


def test_the_small_pictures_of_a_movement_count_as_before() -> None:
    """They are 640 wide and come without the setting too; a new estimate would move the moment at which the history is cut."""
    assert screen(1, 640, 268).estimate_image_tokens() == screen(1, 640, 360).estimate_image_tokens() == 512
