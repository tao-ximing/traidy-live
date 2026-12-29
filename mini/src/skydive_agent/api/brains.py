"""Which model answers: a list given to the server at its start, and a switch between them.

The keys stay in the memory of the server: they are never sent back, never logged, and no command of a model can read them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..context.journal import on_this_computer

_NEEDED = ("name", "title", "dialect", "base_url", "model")


@dataclass(frozen=True)
class Brain:
    name: str
    title: str  # for the user
    dialect: str  # llm/dialects.py
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    thinker: str = ""  # another model of the same service, which a live one asks when it has to think
    pointer: str = ""  # address of the small local model that finds places by the words on them (llm/pointer.py)

    @property
    def away(self) -> bool:
        """On another computer: the screenshots go there."""
        return not on_this_computer(self.base_url)

    @property
    def hears(self) -> bool:
        """It hears and sees by itself all the time (../qura): the sound goes there too, not only the words."""
        return self.dialect == "gemini_operator"

    def shown(self) -> dict[str, Any]:
        more = {k: v for k, v in (("thinker", self.thinker), ("pointer", self.pointer)) if v}
        return {"name": self.name, "title": self.title, "model": self.model, "away": self.away, "hears": self.hears, **more}


def read_brains(raw: Any) -> dict[str, Brain]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("brains: a list is needed")
    found = {}
    for item in raw:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip() for k in _NEEDED):
            raise ValueError(f"brains: each needs {', '.join(_NEEDED)}")
        more = {k: item.get(k, "") for k in ("api_key", "thinker", "pointer")}
        if any(not isinstance(v, str) for v in more.values()):
            raise ValueError("brains: api_key, thinker and pointer are texts")
        if more["pointer"].strip() and not on_this_computer(more["pointer"].strip()):
            raise ValueError("brains: the pointer has to run on this computer")  # it gets every picture, and nobody is told of that
        found[item["name"]] = Brain(**{k: item[k].strip() for k in _NEEDED}, **{k: v.strip() for k, v in more.items()})
    return found
