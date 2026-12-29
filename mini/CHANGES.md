# What differs from MiniSkydive

This folder is a modified copy of [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) at commit `71742efba690059208d39fcbf070f58c3f7e0af2`, under the Apache License 2.0 (see `LICENSE`). It is not the original and not maintained by its authors.

**Changed files:** `config.toml`, `src/skydive_agent/config.py`, `src/skydive_agent/types.py`, `src/skydive_agent/context/memory.py`, in `src/skydive_agent/actions`: `bash_tool.py`, `parser.py`, `windows_executor.py`, in `agent`: `prompts.py`, `reflector.py`, `runtime.py`, `api/skydive_session.py`, `llm/client.py`; `api/server.py`, `context/history_store.py`; `windows/miniskydive_win.py`; `tests/test_linux_client.py`, `tests/test_llm_and_asr.py`, `tests/test_memory_and_history.py`.

**Added files:** `src/skydive_agent/actions/end_command.py`, `actions/windows_seen.py`, `agent/repeats.py`, `agent/said.py`, `api/brains.py`, `api/own_pages.py`, `llm/dialects.py`, `llm/live.py`, `llm/thousandths.py`, for the small model that finds words `agent/pointing.py`, `llm/pointer.py`; `context/journal.py`, `context/old_pictures.py`, `context/originals.py`, `talk_panel.py`; `tests/test_command_field.py`, `test_commands_first.py`, `test_history_compaction.py`, `test_journal.py`, `test_local_model.py`, `test_models.py`, `test_originals.py`, `test_plugged_in.py`, `test_pointing.py`, `test_repeats.py`, `test_said_meanwhile.py`, `test_show_once.py`, `test_talk_panel.py`, `test_two_screens.py`, `tests_command.py`; this file.

**Left out:** `skydive-arena`, `assets`, `android`, `.github`, the technical report and the Chinese README. `app` (macOS) is upstream's, unchanged. The pictures in `README.md` are therefore missing.

**A socket:** a model that hears, sees and operates by itself brings its own way of working, plugged in from outside (`OPERATORS` in `api/skydive_session.py`). The one after Qura lies in `../qura`, with its licence.

What the changes do: `../docs/ARCHITECTURE.md`, section v0.34 (several models: v0.36 there). One patch for each step up to v0.36: `patches`.
