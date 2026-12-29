"""One step as the model asks for it, checked before anything is done, and what has come of it."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from skydive_agent.actions.windows_executor import resolve_windows_vk

from .screen_text import Reading, clean

CLICKS = ("click", "double_click", "right_click")
ACTIONS = (*CLICKS, "type", "press", "menu", "open_app", "open_url", "scroll", "drag", "long_press", "slide", "wait", "inspect")
DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
TEXT_LONGEST = 4000
HOLD_MS, HOLD_MOST_MS = 700, 5000
WAIT_MOST_MS = 8000
SCROLL_PIXELS = 600  # one step of `amount`
_VERBS = {
    "click": "点", "double_click": "双击", "right_click": "右键点", "type": "输入", "press": "按", "menu": "菜单", "open_app": "打开", "open_url": "打开网址",
    "scroll": "滚动", "drag": "拖", "long_press": "长按", "slide": "调到", "wait": "等画面变化", "inspect": "细读窗口",
}

Place = tuple[int, int]


class BadStep(ValueError):
    """The model has asked for something that cannot be done as it is; the message goes back to it."""


@dataclass(frozen=True)
class Step:
    action: str
    target: str = ""
    destination: str = ""
    text: str = ""
    keys: tuple[str, ...] = ()
    value: float | None = None
    nth: int | None = None
    ms: int | None = None
    at: Place | None = None  # where the model saw it in the picture, in pixels of the screen
    to: Place | None = None
    direction: str = "down"
    amount: int = 1
    words: str = ""  # what is written on the target, where the text of the window has no name for it
    spotted: str = ""  # what was found in the picture for a target without a name (operator_aim.py)
    read: bool = False  # its words were read at that place, so it is no guess
    risk: bool = False  # pressing that would send, delete or cost money

    @property
    def signature(self) -> tuple[Any, ...]:
        """Two steps with the same one are the same step again."""
        return (self.action, self.target, self.destination, self.text, self.keys, self.value, self.nth, self.at if not self.target else None,
                self.to if not self.destination else None, self.direction)

    @property
    def shown(self) -> str:
        """For the user."""
        place = self.target or (f"画面上 {self.at[0]},{self.at[1]} 处" if self.at else "")
        rest = {
            "type": f"“{self.text}”" + (f" 到“{place}”" if place else ""), "press": "+".join(self.keys), "open_app": self.text, "open_url": self.text, "wait": "", "inspect": "",
            "scroll": {"up": "向上", "down": "向下", "left": "向左", "right": "向右"}[self.direction], "drag": f"“{place}”到“{self.destination or self.to}”",
            "slide": f"{self.value:g}（{place}）" if self.value is not None else place,
        }.get(self.action, f"“{place}”")
        return f"{_VERBS[self.action]} {rest}".strip()


def _whole(args: Mapping[str, Any], name: str, least: int, most: int) -> int | None:
    value = args.get(name)
    if value is None or value == "":
        return None
    try:
        return max(least, min(most, int(float(value))))
    except (TypeError, ValueError):
        raise BadStep(f"{name} 要写数字") from None


def pixel_of(x: float, y: float, screen: tuple[int, int]) -> Place:
    """Thousandths of the picture as pixels of the screen."""
    return round(x / 1000 * (screen[0] - 1)), round(y / 1000 * (screen[1] - 1))


def thousandths_of(at: Place | None, screen: tuple[int, int]) -> Place | None:
    return None if at is None else (round(at[0] / max(1, screen[0] - 1) * 1000), round(at[1] / max(1, screen[1] - 1) * 1000))


def _place(args: Mapping[str, Any], x: str, y: str, screen: tuple[int, int]) -> Place | None:
    """0 to 1000 of the picture, as the model sees it, to pixels."""
    across, down = args.get(x), args.get(y)
    if across is None and down is None:
        return None
    try:
        nx, ny = float(across), float(down)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise BadStep(f"{x} 和 {y} 要一起给，都是 0 到 1000 的数字") from None
    if not (0 <= nx <= 1000 and 0 <= ny <= 1000):
        raise BadStep(f"{x} 和 {y} 要在 0 到 1000 之间")
    return pixel_of(nx, ny, screen)


def keys_of(text: str) -> tuple[str, ...]:
    """`Ctrl+Shift+S` as the names the hands know."""
    names = {"control": "ctrl", "command": "ctrl", "cmd": "ctrl", "return": "enter", "escape": "esc", "option": "alt", "del": "delete", "windows": "win", "super": "win"}
    raw = text.strip().lower()
    parts = ["+"] if raw == "+" else [p.strip() for p in raw.replace(" ", "").removesuffix("++").split("+")] + (["+"] if raw.endswith("++") else [])
    keys = tuple(names.get(p, p) for p in parts if p)
    unknown = [k for k in keys if resolve_windows_vk(k, in_combo=len(keys) > 1) is None and not (len(keys) == 1 and len(k) == 1)]
    if not keys or unknown:
        raise BadStep(f"不认识的按键：{'、'.join(unknown) or text!r}")
    return keys


def read_step(args: Mapping[str, Any], screen: tuple[int, int]) -> Step:
    action = str(args.get("action") or "").strip().lower()
    if action not in ACTIONS:
        raise BadStep(f"没有动作 {action!r}，只有：{'、'.join(ACTIONS)}")
    text = str(args.get("text") or "")
    if len(text) > TEXT_LONGEST:
        raise BadStep(f"一次最多输入 {TEXT_LONGEST} 个字，分几次输入")
    try:
        value = None if args.get("value") in (None, "") else float(args["value"])
    except (TypeError, ValueError):
        raise BadStep("value 要写数字") from None
    direction = str(args.get("direction") or "down").strip().lower()
    step = Step(
        action=action, target=clean(str(args.get("target") or "")), destination=clean(str(args.get("destination") or "")), text=text,
        keys=keys_of(str(args.get("keys") or args.get("text") or "")) if action == "press" else (), value=value,
        nth=_whole(args, "nth", 1, 200), ms=_whole(args, "ms", 0, 60_000), at=_place(args, "x", "y", screen), to=_place(args, "x2", "y2", screen),
        direction=direction if direction in DIRECTIONS else "down", amount=_whole(args, "amount", 1, 10) or 1, words=clean(str(args.get("words") or "")),
    )
    _complete(step)
    return step


def _complete(step: Step) -> None:
    somewhere = bool(step.target or step.at)
    lacking = {
        "type": not step.text and "text：要输入的文字", "open_app": not (step.text or step.target) and "text：应用名", "open_url": not (step.text or step.target) and "text：网址",
        "menu": not step.target and "target：菜单路径，例如 文件 > 另存为", "slide": (not somewhere and "target：滑杆的名称") or (step.value is None and "value：目标数值"),
        "drag": (not somewhere and "target：起点") or (not (step.destination or step.to) and "destination：终点"),
        **{a: not somewhere and "target：目标名称" for a in (*CLICKS, "long_press")},
    }.get(step.action)
    if lacking:
        raise BadStep(f"{step.action} 还缺 {lacking}")


@dataclass(frozen=True)
class Outcome:
    """`changed` the text of the window has changed; `visual` only the picture can tell; `focused` the cursor is in the field now;
    `satisfied` it was so already; `unchanged` nothing has come of it; `failed` it was not done; `ask` the user has to be asked first."""
    seen: str
    detail: str = ""
    reading: Reading | None = None
    whole: bool = False  # tell the whole text, not only what has changed

    @property
    def good(self) -> bool:
        return self.seen in ("changed", "visual", "focused", "satisfied")
