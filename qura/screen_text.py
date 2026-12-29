"""A window as text: its controls with their names and states, what has changed since the last look, and which control a name means.

Nothing here asks Windows; `windows_text.py` does and fills these in. The idea of working by the names of controls, and the way a
change is told (`+` new, `-` gone), are taken from Qura (github.com/buuzzy/Qura, Apache 2.0).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

Rect = tuple[int, int, int, int]  # left, top, right, bottom, in pixels of the desktop

TEXT, FIELD, DOCUMENT, SLIDER = "文本", "输入框", "文档", "滑杆"
WRITABLE = frozenset({FIELD, DOCUMENT, "下拉", "数值框"})
NAME_MOST, TEXT_MOST, VALUE_MOST = 80, 260, 160  # letters shown of one line
_KIND_WORDS = ("按钮", "链接", "输入框", "复选框", "勾选框", "选项", "标签页", "标签", "菜单", "滑杆", "列表项")
_ACCELERATOR = re.compile(r"\s*\(&?[A-Za-z0-9]\)\s*(?=$|\.|…)|&(?=\w)")  # 文件(F), &File
_TAIL = re.compile(r"(?:\s*(?:\.{3}|…))+$")
_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class Control:
    kind: str
    name: str
    rect: Rect
    value: str = ""
    flags: tuple[str, ...] = ()  # 禁用, 已选, 展开 …
    span: tuple[float, float, float] | None = None  # of a slider: value, least, most
    focused: bool = False
    password: bool = False
    quiet: bool = False  # can be found by its name, but is not listed: the empty cells of a sheet
    element: Any = field(default=None, compare=False, repr=False)  # Windows' own object, only for the thread that reads

    @property
    def middle(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2

    @property
    def shown(self) -> str:
        return clip(self.name, TEXT_MOST if self.kind == TEXT else NAME_MOST)

    def line(self) -> str:
        head = f"[{'·'.join((self.kind, *self.flags))}] "
        if self.span is not None:
            now, least, most = self.span
            return f"{head}{self.shown or '滑杆'} · 值 {now:g}（{least:g}–{most:g}）"
        if self.kind in WRITABLE:
            value = "（密码，不读取）" if self.password else clip(self.value, TEXT_MOST * 6 if self.kind == DOCUMENT else VALUE_MOST)
            return f"{head}{self.shown}={value}" if self.shown else f"{head}{value}"
        return head + self.shown + (f"={clip(self.value, VALUE_MOST)}" if self.value else "")


@dataclass(frozen=True)
class Reading:
    window: int = 0
    app: str = ""
    title: str = ""
    controls: tuple[Control, ...] = ()
    private: bool = False  # the window belongs to the user alone: neither read nor operated
    windows: frozenset[int] = frozenset()  # it and its open menus and lists
    ms: float = 0.0

    @property
    def lines(self) -> tuple[str, ...]:
        return tuple(c.line() for c in self.controls if not c.quiet)

    @property
    def state(self) -> tuple[Any, ...]:
        return (self.window, self.title, self.lines)

    @property
    def calm(self) -> tuple[Any, ...]:
        """The same without numbers: a running clock does not mean that the window is still changing."""
        return (self.window, _DIGITS.sub("#", self.title), tuple(_DIGITS.sub("#", line) for line in self.lines))

    @property
    def focus(self) -> Control | None:
        return next((c for c in self.controls if c.focused), None)


def clean(text: str | None) -> str:
    plain = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") or c == "\ufffc" else c for c in text or "" if unicodedata.category(c) != "Cf")
    return " ".join(plain.split())


def clip(text: str, most: int) -> str:
    return text if len(text) <= most else text[:most] + "…"


def key(name: str) -> str:
    """What two names are compared by."""
    return " ".join(unicodedata.normalize("NFKC", clean(name)).casefold().split())


def bare(name: str) -> str:
    """Without the letter of the keyboard and the dots of a menu: 新建(N)... is 新建."""
    plain = unicodedata.normalize("NFKC", name.split("\t")[0])
    return key(_TAIL.sub("", _ACCELERATOR.sub("", plain)))


def fit(lines: Iterable[str], limit: int) -> str:
    """As many lines as the limit allows, in their order; when they are too many, what can be operated goes before plain text."""
    rows = list(lines)
    if sum(len(r) + 1 for r in rows) <= limit:
        return "\n".join(rows)
    room, keep = limit, set()
    for wanted in (lambda r: not r.startswith(f"[{TEXT}"), lambda r: True):
        share = room if keep else int(limit * 0.7)
        for i, row in enumerate(rows):
            if i not in keep and wanted(row) and len(row) + 1 <= share:
                keep.add(i)
                share -= len(row) + 1
                room -= len(row) + 1
    left_out = len(rows) - len(keep)
    return "\n".join([*(rows[i] for i in sorted(keep)), f"（还有 {left_out} 行没有列出；缺目标时用 inspect）"])


def told(before: Reading | None, now: Reading, limit: int, *, whole: bool = False) -> str:
    """What the model gets: only the changes if it has seen this window, else everything."""
    if now.private:
        return "（这个窗口只属于用户，不读取也不操作）"
    if not now.controls:
        return "（这个窗口没有可读文本，请看画面）"
    full = "当前完整：\n" + fit(now.lines, limit)
    if whole or before is None or before.window != now.window or not before.controls:
        return full
    was, new = Counter(before.lines), Counter(now.lines)
    come, gone = new - was, was - new
    if not come and not gone:
        return "（没有变化）"
    rows = [f"- {line}" for line in _in_order(before.lines, gone)] + [f"+ {line}" for line in _in_order(now.lines, come)]
    changes = "相对上一步的变化：\n" + "\n".join(rows)
    return changes if len(changes) < min(limit, len(full)) else full


def _in_order(lines: Iterable[str], wanted: Counter[str]) -> list[str]:
    left, out = Counter(wanted), []
    for line in lines:
        if left[line] > 0:
            left[line] -= 1
            out.append(line)
    return out


@dataclass(frozen=True)
class Found:
    control: Control | None = None
    many: int = 0  # so many have this name and nothing tells which
    near: tuple[str, ...] = ()  # names that look like it


def find(reading: Reading, target: str, *, nth: int | None = None, at: tuple[int, int] | None = None, kinds: frozenset[str] | None = None) -> Found:
    """The control that `target` names. Names must agree; one that only resembles it is offered, never taken."""
    pool = [c for c in reading.controls if (c.name or c.kind in WRITABLE or c.kind == SLIDER) and (kinds is None or c.kind in kinds)]
    hits: list[Control] = []
    for same in _ways(target):
        hits = [c for c in pool if same(c)]
        if hits:
            break
    if not hits:
        want = bare(target)
        near = [c.shown for c in pool if want and c.name and (want in bare(c.name) or bare(c.name) in want)]
        return Found(near=tuple(dict.fromkeys(near))[:6])
    operable = [c for c in hits if c.kind != TEXT]
    hits = _without_nested(operable or hits)
    if nth is not None:
        return Found(control=hits[nth - 1]) if nth <= len(hits) else Found(many=len(hits))
    if len(hits) == 1:
        return Found(control=hits[0])
    if at is not None:
        return Found(control=min(hits, key=lambda c: (c.middle[0] - at[0]) ** 2 + (c.middle[1] - at[1]) ** 2))
    return Found(many=len(hits))


def _ways(target: str) -> list[Any]:
    want, plain = key(target), bare(target)
    ways: list[Any] = [lambda c: want in (key(c.name), key(c.shown)), lambda c: bool(plain) and plain == bare(c.name)]
    for word in _KIND_WORDS:  # 出牌按钮 means the button 出牌
        if want.endswith(word) and (rest := bare(want.removesuffix(word))):
            ways.append(lambda c, rest=rest: c.kind != TEXT and rest == bare(c.name))
            break
    if want in ("文档正文", "正文", "文本区", "编辑区", "文档"):
        ways.append(lambda c: c.kind == DOCUMENT)
    if want in ("输入框", "文本框"):
        ways.append(lambda c: c.kind == FIELD)
    return ways


def _inside(inner: Rect, outer: Rect) -> bool:
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def _without_nested(hits: list[Control]) -> list[Control]:
    """A list entry and the link in it often have one name: they are one thing, and the inner one is meant."""
    return [c for i, c in enumerate(hits)
            if not any(j != i and _inside(o.rect, c.rect) and (o.rect != c.rect or j > i) for j, o in enumerate(hits))]


def without_repeats(controls: Iterable[Control]) -> tuple[Control, ...]:
    """The text inside a button repeats the name of the button."""
    out: list[Control] = []
    holders: list[Control] = []
    for c in controls:
        if c.kind == TEXT:
            if any(_inside(c.rect, h.rect) and key(c.name) in key(f"{h.name} {h.value}") for h in holders[-12:]):
                continue
        else:
            holders.append(c)
        out.append(c)
    return tuple(out)
