"""The same action is not done twice because the screen was slow to answer."""
from __future__ import annotations

import asyncio
import io
import json
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from skydive_agent.agent.repeats import Acted, Go, before_repeating, carried_out, same_action
from skydive_agent.agent.runtime import SkyDiveRuntime
from skydive_agent.audio.asr import MockASR
from skydive_agent.config import AppConfig, VADConfig
from skydive_agent.context.history_store import HistoryStore
from skydive_agent.llm.client import Cut, LLMCallResult
from skydive_agent.types import ActionCommand, ActionResult, ScreenFrame


def screen(text: str = "", fill: tuple[int, int, int] = (240, 240, 240), button: tuple[int, int, int] | None = None) -> ScreenFrame:
    im = Image.new("RGB", (960, 400), fill)
    if button:
        ImageDraw.Draw(im).rectangle((20, 65, 180, 135), fill=button)
    ImageDraw.Draw(im).text((100, 100), text, fill=(0, 0, 0), font_size=28)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return ScreenFrame(jpeg_bytes=buf.getvalue(), width=960, height=400)


def click(x: int = 100, y: int = 100, verb: str = "click", **more: object) -> ActionCommand:
    return ActionCommand(verb=verb, args={"x": x, "y": y, "button": "left", **more}, raw=f"{verb} {x} {y} left")


EMPTY, ONE, TWO = screen("Cart (0)"), screen("Cart (1)"), screen("Cart (2)")
LIT, NEW_PAGE = screen("Cart (0) ##"), screen("Thank you", fill=(120, 160, 220))
BUTTON, LIT_BUTTON = screen(button=(240, 130, 30)), screen(button=(190, 90, 10))
WHEEL = [screen("Cart (0)  /"), screen("Cart (0)  -"), screen("Cart (0)  |")]


class Screen:
    """Shows one picture after the other, the last one for good; time passes only by waiting."""

    def __init__(self, *shown: ScreenFrame) -> None:
        self.shown, self.now, self.looks = list(shown), 100.0, 0

    async def look(self) -> ScreenFrame:
        self.looks += 1
        return self.shown.pop(0) if len(self.shown) > 1 else self.shown[0]

    async def sleep(self, seconds: float) -> None:
        self.now += seconds

    def verdict(self, last: Acted | None, cmd: ActionCommand, shown: ScreenFrame, step: int = 2, hold_s: float = 3.0) -> Go:
        return asyncio.run(before_repeating(last, step, cmd, shown, self.look, hold_s, clock=lambda: self.now, sleep=self.sleep))

    def ask(self, last: Acted | None, cmd: ActionCommand, shown: ScreenFrame, step: int = 2, hold_s: float = 3.0) -> bool:
        return self.verdict(last, cmd, shown, step, hold_s) is Go.LATE


def acted(before: ScreenFrame = EMPTY, at: float = 99.0, **more: object) -> Acted:
    return Acted(step=1, command=click(), before=before, at=at, **more)  # type: ignore[arg-type]


def test_the_page_has_answered_while_the_model_was_thinking() -> None:
    assert Screen(ONE).ask(acted(), click(), EMPTY)


def test_it_waits_for_a_slow_page() -> None:
    page = Screen(EMPTY, EMPTY, EMPTY, EMPTY, ONE)
    assert page.ask(acted(), click(), EMPTY)
    assert page.now > 100


def test_a_page_that_never_answers_gets_the_second_click_in_the_end() -> None:
    page = Screen(EMPTY)
    assert not page.ask(acted(), click(), EMPTY)
    assert 102 <= page.now <= 102.3


def test_the_page_had_answered_when_the_model_looked_no_waiting() -> None:
    page = Screen(NEW_PAGE)
    assert not page.ask(acted(), click(), NEW_PAGE)
    assert page.now == 100 and page.looks == 0


def test_a_button_that_lights_up_is_no_answer_yet() -> None:
    page = Screen(LIT, LIT, LIT, NEW_PAGE)
    assert page.ask(acted(), click(), LIT)
    assert page.now > 100


def test_a_large_button_that_lights_up_is_no_answer_yet_either() -> None:
    page = Screen(LIT_BUTTON, LIT_BUTTON, NEW_PAGE)
    assert page.ask(acted(before=BUTTON), click(), LIT_BUTTON)
    assert page.now > 100


def test_a_turning_wheel_is_no_answer_and_the_page_behind_it_is() -> None:
    assert not Screen(*WHEEL * 20).ask(acted(), click(), EMPTY)
    assert Screen(*WHEEL * 3, NEW_PAGE).ask(acted(), click(), EMPTY)


def test_a_model_that_took_long_gets_the_answer_without_waiting() -> None:
    page = Screen(NEW_PAGE)
    assert page.ask(acted(at=90.0), click(), EMPTY)
    assert page.now == 100
    assert Screen(ONE).ask(acted(at=90.0), click(), EMPTY)  # a small answer is looked at twice


def test_a_game_that_always_moves_is_never_held_up() -> None:
    page = Screen(NEW_PAGE, EMPTY, NEW_PAGE)
    assert not page.ask(acted(before=NEW_PAGE), click(), EMPTY)
    assert page.now == 100


@pytest.mark.parametrize("cmd", [click(300, 100), click(verb="double_click"), ActionCommand(verb="press", args={"key": "enter"}, raw="press enter")])
def test_another_action_is_not_held(cmd: ActionCommand) -> None:
    page = Screen(ONE)
    assert not page.ask(acted(), cmd, EMPTY)
    assert page.looks == 0


def test_twice_in_one_answer_is_meant() -> None:
    page = Screen(ONE)
    assert not page.ask(acted(), click(), EMPTY, step=1)
    assert page.looks == 0


def test_it_is_held_back_only_once() -> None:
    assert not Screen(ONE).ask(acted(told=True), click(), EMPTY)


def test_without_a_picture_or_a_limit_nothing_is_held() -> None:
    assert not Screen(ONE).ask(None, click(), EMPTY)
    assert not Screen(ONE).ask(acted(), click(), EMPTY, hold_s=0)


def test_only_a_repetition_that_has_waited_frees_the_next_ones() -> None:
    assert Screen(EMPTY).verdict(acted(), click(), EMPTY) is Go.WAITED
    assert Screen(NEW_PAGE).verdict(acted(), click(), NEW_PAGE) is Go.NOW
    # the next photograph came at once, so nothing has waited: the third is looked at again
    assert not carried_out(acted(), 2, click(), EMPTY, 100.0, Go.NOW).told
    freed = carried_out(acted(), 2, click(), EMPTY, 100.0, Go.WAITED)
    assert freed.told and carried_out(freed, 3, click(), EMPTY, 101.0, Go.NOW).told
    assert not carried_out(freed, 3, click(300, 300), EMPTY, 101.0, Go.NOW).told


def test_the_left_button_need_not_be_named() -> None:
    bare = ActionCommand(verb="click", args={"x": 100, "y": 100}, raw="click 100 100")
    assert same_action(bare, click()) and same_action(click(), bare)
    assert not same_action(bare, ActionCommand(verb="click", args={"x": 100, "y": 100, "button": "right"}, raw="click 100 100 right"))


def test_a_few_pixels_beside_it_is_the_same_place() -> None:
    assert same_action(click(100, 100), click(106, 97))
    assert not same_action(click(100, 100), click(140, 100))
    assert same_action(ActionCommand(verb="type", args={"text": "a"}, raw='type "a"'), ActionCommand(verb="type", args={"text": "a"}, raw='type "a"'))


# --- in the program: a cart whose page answers late -------------------------------------------------------------------------------
class Cart:
    """One click puts one thing into the cart; the page shows it only `late` looks after the click."""

    def __init__(self, late: int, lights_up: bool = False) -> None:
        self.late, self.lights_up, self.done, self.left = late, lights_up, [], 0

    async def execute(self, command: ActionCommand, frame: ScreenFrame | None = None) -> ActionResult:
        self.done.append(command.raw)
        if command.verb == "click":
            self.left = self.late
        return ActionResult(command=command, ok=True)

    def page(self, seq: int) -> ScreenFrame:
        clicks = sum(raw.startswith("click") for raw in self.done)
        if self.left > 0:
            self.left -= 1
            clicks -= 1
        shown = LIT if self.lights_up and 0 < self.left < self.late - 1 else (EMPTY, ONE, TWO)[min(clicks, 2)]
        return ScreenFrame(jpeg_bytes=shown.jpeg_bytes, width=960, height=400, seq=seq)


class Answers:
    """Says one answer after the other and keeps what it was asked."""

    last_usage: dict[str, int] = {}
    last_ttft_ms = 1.0

    def __init__(self, *answers: str | list[str]) -> None:
        self.answers, self.asked, self.told, self.meanwhile = list(answers), [], [], lambda: None

    async def stream_fast_action(self, messages: list[dict]) -> AsyncIterator[str]:
        content = messages[-1]["content"]
        self.asked.append(content if isinstance(content, str) else content[0]["text"])
        self.meanwhile()
        answer = self.answers.pop(0)
        for piece in [answer] if isinstance(answer, str) else answer:
            yield piece
            if not isinstance(answer, str):
                await asyncio.sleep(0.8)  # it is still being written

    async def reflect_low_thinking(self, messages: list[dict]) -> LLMCallResult:
        more = bool(self.answers)  # while there is something left to say
        return LLMCallResult(content=json.dumps({"task_completed": not more, "should_continue": more, "next_action_plan": "go on" if more else "", "command": ""}))

    async def aclose(self) -> None:
        return None


def shopping(tmp_path: Path, late: int, hold_ms: int, *answers: str | list[str], pushed: bool = False, say: str = "", stop: bool = False, lights_up: bool = False,
             speaks: bool = False, cart: Cart | None = None) -> tuple[Cart, Answers]:
    cfg = AppConfig(vad=VADConfig(backend="energy"))
    cfg.agent.dry_run, cfg.agent.post_action_settle_ms, cfg.agent.repeat_hold_ms, cfg.agent.post_action_fresh_timeout_ms = False, 0, hold_ms, 0
    cart, llm = cart or Cart(late, lights_up), Answers(*answers)
    rt = SkyDiveRuntime(cfg, llm=llm, asr=MockASR(), executor=cart, history=HistoryStore(tmp_path, session_id="cart"), frame_provider=cart.page)  # type: ignore[arg-type]
    if pushed:  # the window sends the new screen by itself while the model is thinking about the old one
        llm.meanwhile = lambda: len(llm.asked) == 2 and rt.update_frame(ONE.jpeg_bytes, 960, 400)

    async def go() -> None:
        task = asyncio.create_task(rt.submit_text("put one into the cart", wait=True))
        while (say or stop) and len(llm.asked) < 2:
            await asyncio.sleep(0.01)
        if speaks:  # begins to speak while the second click waits, and is understood only after the waiting is over
            await asyncio.sleep(0.1)
            rt.set_soft_pause(True)
            await asyncio.sleep(1.5)
        if say or stop:
            await asyncio.sleep(0.2)  # the second click is waiting now
            await (rt.stop_current(reason="test") if stop else rt.submit_text(say))
        await task
        llm.told = [t.text for t in rt.memory._turns if t.role == "assistant"]
    asyncio.run(go())
    return cart, llm


ONCE_MORE = ("click 100 100 left", 'click 100 100 left\ndone "it is in the cart"', 'done "one is in the cart"')


def test_a_late_page_does_not_get_a_second_click(tmp_path: Path) -> None:
    cart, llm = shopping(tmp_path, 3, 3000, *ONCE_MORE)
    assert cart.done.count("click 100 100 left") == 1
    assert "it is in the cart" not in " ".join(cart.done)  # written before the page had answered
    assert "not repeated" in llm.asked[2]


def test_without_the_hold_it_would_have(tmp_path: Path) -> None:
    cart, _ = shopping(tmp_path, 3, 0, *ONCE_MORE)
    assert cart.done.count("click 100 100 left") == 2


def test_a_button_that_lights_up_later_does_not_let_the_second_click_through(tmp_path: Path) -> None:
    cart, _ = shopping(tmp_path, 9, 4000, "click 100 100 left", "click 100 100 left", "click 100 100 left", 'done "one"', lights_up=True)
    assert cart.done.count("click 100 100 left") == 1


def test_a_refused_click_was_none(tmp_path: Path) -> None:
    class Refuses(Cart):
        async def execute(self, command: ActionCommand, frame: ScreenFrame | None = None) -> ActionResult:
            first = not self.done
            result = await super().execute(command, frame)
            return replace(result, ok=False, error="refused") if first else result
    began = time.monotonic()
    cart, _ = shopping(tmp_path, 0, 8000, "click 100 100 left", "click 100 100 left", 'done "one"', cart=Refuses(0))
    assert cart.done.count("click 100 100 left") == 2
    assert time.monotonic() - began < 5


def test_a_row_of_them_waits_only_once(tmp_path: Path) -> None:
    began = time.monotonic()
    cart, _ = shopping(tmp_path, 0, 2000, *["click 100 100 left"] * 5, 'done "five"')
    assert cart.done.count("click 100 100 left") == 5
    assert 2 <= time.monotonic() - began < 4


def test_two_on_a_slow_page_are_two(tmp_path: Path) -> None:
    cart, _ = shopping(tmp_path, 4, 700, *["click 100 100 left"] * 4, 'done "two"')
    # the first; one held until it shows; the second; one held until that shows
    assert cart.done.count("click 100 100 left") == 2


def test_what_the_user_says_while_it_waits_counts(tmp_path: Path) -> None:
    cart, llm = shopping(tmp_path, 99, 1000, "click 100 100 left", "click 100 100 left", 'done "stopped at one"', say="no, one is enough")
    assert cart.done.count("click 100 100 left") == 1
    assert "one is enough" in llm.asked[2]


def test_stopping_does_not_wait(tmp_path: Path) -> None:
    began = time.monotonic()
    cart, _ = shopping(tmp_path, 99, 20_000, "click 100 100 left", "click 100 100 left", stop=True)
    assert cart.done.count("click 100 100 left") == 1
    assert time.monotonic() - began < 5


def test_what_counts_is_the_picture_the_model_saw_not_the_newest(tmp_path: Path) -> None:
    cart, _ = shopping(tmp_path, 2, 3000, *ONCE_MORE, pushed=True)
    assert cart.done.count("click 100 100 left") == 1


def test_no_click_goes_off_while_the_user_is_saying_stop(tmp_path: Path) -> None:
    cart, _ = shopping(tmp_path, 99, 600, "click 100 100 left", "click 100 100 left", stop=True, speaks=True)
    assert cart.done.count("click 100 100 left") == 1


def test_what_was_left_out_is_not_remembered_as_done(tmp_path: Path) -> None:
    _, llm = shopping(tmp_path, 1, 3000, "click 100 100 left", ['click 100 100 left\npress enter\n', "say ok"], stop=True)
    assert "interrupted" in llm.told[-1]
    assert "press enter" not in llm.told[-1] and "click" not in llm.told[-1]


def test_a_new_answer_to_new_words_is_carried_out(tmp_path: Path) -> None:
    cart, _ = shopping(tmp_path, 1, 3000, "click 100 100 left", ["click 100 100 left\n", Cut(1), "press escape\n"], 'done "closed"')
    assert cart.done.count("click 100 100 left") == 1
    assert "press escape" in cart.done


WORDS_FOR_NUMBERS = '{"verb": "click", "x": "100", "y": "100", "button": "left"}'


@pytest.mark.parametrize("hold_ms", [0, 600])
def test_a_place_written_as_words_does_not_end_the_task(tmp_path: Path, hold_ms: int) -> None:
    cart, _ = shopping(tmp_path, 99, hold_ms, WORDS_FOR_NUMBERS, "click 100 100 left", 'done "tried twice"')
    assert len([x for x in cart.done if "click" in x]) == 2 and any("tried twice" in x for x in cart.done)


def test_a_place_written_as_words_is_the_same_place() -> None:
    words = ActionCommand(verb="click", args={"x": "104", "y": "100"}, raw="")
    assert same_action(words, click()) and same_action(click(), words)
    assert not same_action(ActionCommand(verb="click", args={"x": "300", "y": "100"}, raw=""), click())
    assert not same_action(ActionCommand(verb="click", args={"x": "left", "y": "100"}, raw=""), click())


def test_switched_off_nothing_of_it_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: object, **__: object) -> None:
        raise AssertionError("it is switched off")

    for name in ("before_repeating", "carried_out"):
        monkeypatch.setattr(f"skydive_agent.agent.runtime.{name}", never)
    cart, _ = shopping(tmp_path, 1, 0, *ONCE_MORE)
    assert cart.done.count("click 100 100 left") == 2
