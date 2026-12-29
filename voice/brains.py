"""The models the voice session can be switched between. The shell is the same for all; what each wants differently is its dialect
(../mini/src/skydive_agent/llm/dialects.py). A cloud model is offered only when its key is in the environment.

`HEARS`: these hear, see and operate by themselves (../qura) and ask a second model when they have to think. Started with one of them, neither
the local model nor the local recognizer is loaded.
`POINTED`: the same cloud models together with a small local one that finds places by the words on them (llm/pointer.py in ../mini). Started
with one of these, all cloud models are offered, with it and without, so that they can be compared by the button on the bar."""
from __future__ import annotations

import os
from collections.abc import Mapping

DEFAULT = "qwen"
LOCAL = (("qwen", "千问", "qwen4"), ("qwen-live", "千问·流式", "qwen4_live"))
GOOGLE = "https://generativelanguage.googleapis.com/v1beta/openai"
AWAY = (
    ("deepseek", "DeepSeek", "deepseek_api", "https://api.deepseek.com/v1", "deepseek-flash", "DEEPSEEK_API_KEY"),
    ("gemini", "Gemini Helium", "gemini", GOOGLE, "gemini-helium", "GEMINI_API_KEY"),
    ("gemini-lite", "Gemini 3.5 Flash-Lite", "gemini_1000", GOOGLE, "gemini-3.5-flash-lite", "GEMINI_API_KEY"),
)
HEARS = (("gemini-live", "Gemini Live", "gemini_operator", "https://generativelanguage.googleapis.com", "gemini-4-live", "gemini-4-helium", "GEMINI_API_KEY"),)
POINTED = (  # name, title, which of the models above, and whether that keeps its second model in the cloud
    ("deepseek+holo", "DeepSeek + Holo", "deepseek", False),
    ("helium+holo", "Helium + Holo", "gemini", False),
    ("live+holo", "Live + Holo", "gemini-live", False),
    ("live+holo+helium", "Live + Holo + Helium", "gemini-live", True),
)
NAMES = tuple(b[0] for b in (*LOCAL, *AWAY, *HEARS, *POINTED))


def offered(endpoint: str, model: str, env: Mapping[str, str] = os.environ) -> list[dict[str, str]]:
    """What POST /v1/brains gets. `endpoint` and `model`: the local engine."""
    here = [dict(name=n, title=t, dialect=d, base_url=endpoint + "/v1", model=model) for n, t, d in LOCAL]
    return here + away(env)


def away(env: Mapping[str, str] = os.environ) -> list[dict[str, str]]:
    """All that work without the local model. Started with one of them it is not loaded: it would take the whole graphics card."""
    there = [dict(name=n, title=t, dialect=d, base_url=url, model=m, api_key=env[key].strip()) for n, t, d, url, m, key in AWAY if env.get(key, "").strip()]
    return there + hearing(env)


def pointed(pointer: str, env: Mapping[str, str] = os.environ) -> list[dict[str, str]]:
    """Those that have the small local model at `pointer` find places for them."""
    known = {b["name"]: b for b in away(env)}
    return [{k: v for k, v in known[of].items() if k != "thinker" or second} | {"name": n, "title": t, "pointer": pointer} for n, t, of, second in POINTED if of in known]


def hearing(env: Mapping[str, str] = os.environ) -> list[dict[str, str]]:
    """Those that need nothing of this computer but its microphone and its screen."""
    return [dict(name=n, title=t, dialect=d, base_url=url, model=m, thinker=thinks, api_key=env[key].strip())
            for n, t, d, url, m, thinks, key in HEARS if env.get(key, "").strip()]
