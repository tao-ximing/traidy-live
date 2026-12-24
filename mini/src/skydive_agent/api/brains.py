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

    @property
    def away(self) -> bool:
        """On another computer: the screenshots go there."""
        return not on_this_computer(self.base_url)

    def shown(self) -> dict[str, Any]:
        return {"name": self.name, "title": self.title, "model": self.model, "away": self.away}


def read_brains(raw: Any) -> dict[str, Brain]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("brains: a list is needed")
    found = {}
    for item in raw:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip() for k in _NEEDED):
            raise ValueError(f"brains: each needs {', '.join(_NEEDED)}")
        key = item.get("api_key", "")
        if not isinstance(key, str):
            raise ValueError("brains: api_key is a text")
        found[item["name"]] = Brain(**{k: item[k].strip() for k in _NEEDED}, api_key=key.strip())
    return found
