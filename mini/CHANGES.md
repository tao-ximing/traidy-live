# What differs from MiniSkydive

This folder is a modified copy of [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) at commit `71742efba690059208d39fcbf070f58c3f7e0af2`, under the Apache License 2.0 (see `LICENSE`). It is not the original and not maintained by its authors.

**Changed files:** `config.toml`, `src/skydive_agent/config.py`, `src/skydive_agent/types.py`, in `src/skydive_agent/actions`: `bash_tool.py`, `parser.py`, `windows_executor.py`, in `agent`: `prompts.py`, `reflector.py`, `runtime.py`, `api/skydive_session.py`, `llm/client.py`; `tests/test_llm_and_asr.py`, `tests/test_memory_and_history.py`.

**Added files:** `src/skydive_agent/actions/end_command.py`, `actions/windows_seen.py`, `agent/said.py`, `context/journal.py`, `context/originals.py`; `tests/test_command_field.py`, `test_commands_first.py`, `test_journal.py`, `test_local_model.py`, `test_originals.py`, `test_said_meanwhile.py`, `test_show_once.py`, `test_two_screens.py`, `tests_command.py`; this file.

**Left out on GitHub:** `skydive-arena`, `assets`, `app` (macOS), `android`, `.github`, the technical report and the Chinese README. The pictures in `README.md` are therefore missing.

What the changes do: `../desk-next/ARCHITECTURE.md`, section v0.34. One patch for each step: `../desk/mini-patches`.
