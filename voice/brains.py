"""The models the voice session can be switched between. The shell is the same for all; what each wants differently is its dialect
(../mini/src/skydive_agent/llm/dialects.py). A cloud model is offered only when its key is in the environment."""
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
NAMES = tuple(b[0] for b in (*LOCAL, *AWAY))


def offered(endpoint: str, model: str, env: Mapping[str, str] = os.environ) -> list[dict[str, str]]:
    """What POST /v1/brains gets. `endpoint` and `model`: the local engine."""
    here = [dict(name=n, title=t, dialect=d, base_url=endpoint + "/v1", model=model) for n, t, d in LOCAL]
    there = [dict(name=n, title=t, dialect=d, base_url=url, model=m, api_key=env[key].strip()) for n, t, d, url, m, key in AWAY if env.get(key, "").strip()]
    return here + there
