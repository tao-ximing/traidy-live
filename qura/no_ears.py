"""MiniSkydive's server without ears, for a model that hears by itself: no recognizer is loaded and no sound is examined here.

Arguments as for sky_ears.py; mini_serve.py --no-ears starts it."""
from __future__ import annotations

from typing import Any


class Vad:
    backend_name = "the model hears by itself"
    in_speech = False

    def reset(self) -> None:
        pass

    def feed(self, _pcm16: bytes) -> list[Any]:
        return []

    def flush(self) -> list[Any]:
        return []


class Asr:
    name = "none"

    def __init__(self, event: Any) -> None:
        self.event = event

    async def prewarm(self) -> None:
        pass

    async def transcribe(self, _pcm: bytes, _rate: int) -> Any:
        return self.event(text="")

    async def aclose(self) -> None:
        pass


def main() -> None:
    from skydive_agent import cli
    from skydive_agent.agent import runtime
    from skydive_agent.audio.asr import ASREvent
    runtime.make_vad = lambda *_: Vad()
    runtime.make_asr = lambda *_: Asr(ASREvent)
    cli.main()
