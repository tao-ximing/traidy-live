from threading import Event

import pytest


@pytest.mark.parametrize("capacity,accepted", [(256, True), (6, False)])
def test_segment_retains_tokens_and_budget(capacity, accepted, monkeypatch):
    from continuation import Turn, Update, install, scope

    turn = Turn([])
    turn.close_token = 90
    u = Update([13, 14], "combined", {})
    turn.pending = u
    turn.prepared.set()
    monkeypatch.setattr(
        scope, "handler", type("Handler", (), {"svc": object()})(), raising=False
    )
    monkeypatch.setattr(scope, "turn", turn, raising=False)
    calls = []

    class EngineFake:
        max_context = capacity

        def prompt_progress(self):
            return {"cache": 3, "total": 6}

        def generate(self, prompt, left, sampling, cancel, file, session, soft, pin):
            calls.append((prompt, left, file))
            if file == "orig":
                yield 10
                assert soft.is_set()
                yield 11
            else:
                yield 90

    install(EngineFake)
    result = list(EngineFake().generate([2, 3], 8, {}, Event(), embeddings="orig"))
    assert u.ack.is_set() and u.accepted == accepted
    if accepted:
        assert calls[1] == ([2, 3, 10, 11, 13, 14], 6, "combined")
        assert result == [10, 11, 90] and u.stats["cached"] == 3
    else:
        assert len(calls) == 1 and result == [10, 11]


def test_grammar_start_moves_past_inserted_observations(monkeypatch):
    from continuation import GPROMPT_KEY, Turn, install, scope, shift_offsets

    inserts = [(4, [13, 14], "a"), (9, [15, 16, 17], "b")]
    assert shift_offsets({GPROMPT_KEY: 3}, inserts)[GPROMPT_KEY] == 3
    assert shift_offsets({GPROMPT_KEY: 4}, inserts)[GPROMPT_KEY] == 6
    assert shift_offsets({GPROMPT_KEY: 8}, inserts)[GPROMPT_KEY] == 13
    assert shift_offsets({"other": 1}, inserts) == {"other": 1}
    original = {GPROMPT_KEY: 8}
    shift_offsets(original, inserts)
    assert original == {GPROMPT_KEY: 8}

    # A forced answer pass after one insert: service positions 0..7 map past the insert.
    turn = Turn([])
    turn.close_token = 90
    turn.inserts.append((4, [13, 14], "combined"))
    monkeypatch.setattr(
        scope, "handler", type("Handler", (), {"svc": object()})(), raising=False
    )
    monkeypatch.setattr(scope, "turn", turn, raising=False)
    seen = []

    class EngineFake:
        max_context = 256

        def generate(self, prompt, left, sampling, cancel, file, session, soft, pin):
            seen.append((prompt, sampling, file))
            yield 7

    install(EngineFake)
    service_ids = [2, 3, 10, 11, 12, 90]
    list(EngineFake().generate(service_ids, 4, {GPROMPT_KEY: 6}, Event(), "orig"))
    prompt, sampling, file = seen[0]
    assert prompt == [2, 3, 10, 11, 13, 14, 12, 90]
    assert sampling[GPROMPT_KEY] == 8 and prompt[sampling[GPROMPT_KEY] :] == []
    assert file == "combined"
