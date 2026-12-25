# Structure: a computer operated by voice

One repository. What runs is `voice` and `mini`; nothing in `eval` is needed for it.

```
start.cmd -> voice/mini_voice.py
               |-- 1. voice/mini_serve.py    server: ears, boundaries, and the agent from mini/src     (Python: mini/.venv)
               |        microphone -> sky_ears.py, live_ears.py, live_asr.py (Confucius on llama-server) -> words --+
               |        screen ------------------------------------------------------------------------ pictures --+-> model -> one action or command
               |                                                                                     protect.py: may this window be touched? -> mouse, keys
               |-- 2. voice/run.py           engine: the local Qwen4 (stream_server.py, steady.py, live_session.py in Basalt's Python)
               `-- 3. mini/windows           the bar with the two columns and the model button           (Python: mini/.venv)
```

| Folder | What it is |
|---|---|
| voice | start, ears, engine, list of models (brains.py), boundaries (protect.py). `check` compares models and ears with made-up speech, `runtime` holds the records (not in git, with pictures of the screen) |
| voice/.venv | the Python that the model's commands get (Word, Excel, PowerPoint), apart from the user's own; not in git |
| mini | our MiniSkydive (upstream 71742ef): the agent, its commands, mouse and keys, the bar. CHANGES.md says what differs, `patches` has the changes one by one. `app` is upstream's Mac app, unchanged |
| eval | the hard evaluation with its 50 tasks. It uses modules of voice and mini, never the other way round |

With Qwen4 nothing leaves this computer; with a cloud model the screenshots and words since it was chosen do. Models are named in voice/config/models.yaml and found through the machine's registry.

## v0.34 - our MiniSkydive: commands first
mini is a copy of MiniSkydive (upstream 71742ef) with our changes. mini/patches holds those up to v0.36 one by one, in order; `git apply -R --directory=mini mini/patches/NAME` takes one back.

```
words -> runtime.submit_text -> fast call (action lines) --escalate--> check (JSON) --command--> run_safe_bash --output, changes--> check ...
              ^  while a task runs: added to its goal                      |
              +-- a whole sentence "停" stops at once                      +-- plan --> fast call --> refusal (private programs) --> mouse, keys
```

- **Commands first.** On Windows the prompt sends work on files, documents, tables, slides and code to a command at once; the screen is for what only the screen can do. A document open in Office is changed where it is open (`GetActiveObject`), not by closing the program.
- **Check:** `{task_completed, should_continue, next_action_plan, command}`, all four required, held to by the engine for Qwen4. Only `command` is run. A command in `next_action_plan` is not run but asked for again; `say "..."` in `command` is told to the user.
- **Command:** run by cmd.exe in the session's folder, 30 s. `python - <<'EOF' … EOF` works on Windows too: the script goes to Python's input. Refused on Windows, with what to do instead: switching the computer off (where it is carried out, not where a text says it), ending programs by force, closing an Office document without saving it, opening a browser, bringing windows to the front, opening a file that is on the screen already, and opening one a third time. After a file is opened the answer says whether its window came. It is over when the command itself has ended; a program it opened stays open and is not waited for. If a window came up, the check that reads the result gets a picture of the screen with it. What a command started is ended with it when it is stopped or takes too long.
- **End of a task:** the user hears the `say` of the last check and which files changed. Without a `say`, the text of that check is told if nothing was said since the user spoke or a command last ran; with nothing in it the task ends without words (a program was opened, the user sees it). Also when the task stops to wait for the user.
- **Originals** (context/originals.py): before a command runs, the files it names, those in the folder it works in and the documents open in Office are copied to `<session>/originals/<time>/` (at most 2000 files, 300 MB). Afterwards the model is told what changed ("6 -> 4 slides"), and the user hears it at the end of the task. A file with the same contents elsewhere is told as moved, not as deleted and new. Not seen: paths put together only inside a script, and what is changed by clicking. The copies are never cleaned up.
- **Voice:** a sentence during a task joins its goal and is seen before the next step; actions chosen before it are not carried out. "停", "等一下", "stop" stops as soon as the word is heard. If the sentence goes on ("等一下再发给他"), the stopped task is taken up again with that sentence added. An action that was chosen but not carried out is told as "still to be done". Sentences are started one after the other, so two at once never become two tasks. Up to 1.1 s of speech the recognizer is told of the short words (sky_ears.SHORT_WORDS; check/short_words.py measures it). "继续" takes a stopped task up again; "停" with nothing running does nothing. It no longer acts because the screen changed or on half a sentence.
- **Log** (context/journal.py): `<session>/journal.jsonl`, one line per event: `n`, `t`, `kind`, data, `prev` (hash of the line before). Kinds: the start with versions and settings, words heard, every model call with its text, time, tokens and cost (0 for the local model), every command with its whole output, files kept and changed, actions with their result, window and person events. Keys and pictures are left out; pictures are files beside it. Read it with `python -m skydive_agent.context.journal FILE --read`.
- **Local engine:** a connection that hangs is given up after 3 s and tried again, three times. Upstream waited 10 s and ended the task.
- **Screen:** upstream took the first monitor of the list, which may be the side screen; ours takes the one Windows calls primary, as the clicks do. The picture shows only that one. Windows on another screen are named to the model in every message (only to a model on this computer, as titles are private); `open_app` with such a title brings the window over; a name that nothing has fails at once and (again only for a model on this computer) names the open windows. A window that `open_app` or a `start` command opens elsewhere is moved to the main screen; the user's other windows stay where they are (actions/windows_seen.py).

mini_voice.py starts, in this order, the server with our ears (mini_serve.py, a free port), the engine (window 65536), and MiniSkydive's bar; ✕ on the bar ends all of it. mini_serve.py checks every click and key against protect.py: chats, mail, notes, the AI apps and terminals are not operated, browsers and Steam are. Commands are checked by their words only (`forbidden`): the files of private programs, passwords and browser profiles, disks, accounts, protection, and deleting whole folders for good. A script that puts such a path together is not caught. Everything is in voice/runtime/voice.

**Window.** Above the bar stand two columns (mini: talk_panel.py): left every sentence of the user, the unfinished one in blue until its whole text replaces it; right the answers, in grey the steps (click, command, plan, failure), and the state in the heading. Messages: `live.transcript` {text, final} -> left; `say`, `error` -> right; `agent.doing` {what: action, command, plan or failed; text} -> right, grey; `computer.label.updated` -> heading. No model is asked for any of it. The mouse goes through the columns and no screenshot contains them, so the model and protect.py see the window behind; that is why they are scrolled with the wheel over the bar. Without tkinter or outside Windows, words and answers are captions as before.

### One shell, several models (v0.36)
The shell is the same for every model. What a model wants differently stands in one entry of `mini/src/skydive_agent/llm/dialects.py`; the list of models is `brains.py`.

```
                        +-- qwen4         ordinary requests to the local engine
shell -> client.py -----+-- qwen4_live    one conversation that stays open in the engine (live.py -> stream_server.py, live_session.py)
 (one message list)     +-- deepseek_api  DeepSeek's own service
                        +-- gemini, gemini_1000   Google's service; _1000: places in thousandths (thousandths.py)
```

| Dialect | Thinking off for an action | A little thinking for a check | Form of a check | Places |
|---|---|---|---|---|
| qwen4, qwen4_live | `chat_template_kwargs.enable_thinking: false` | the same switch, effort `low` | held to a schema | pixels |
| deepseek_api | `thinking: disabled` | `thinking: enabled`, effort `low` | JSON only; a wrong form is asked for once more | pixels |
| gemini | cannot be switched off: effort `minimal`, or `low` where the model refuses that | effort `low` | held to a schema | pixels |
| gemini_1000 | as above | as above | as above | thousandths of the picture |

- **Switch.** The launcher gives the server the list with `POST /v1/brains {brains, use}`; keys stay in the server's memory and are in no answer, no log and no environment of a command. The button on the bar sends `{use: name}`. Events: `session.brains` {brains, now} when a window connects, `brain.used` {name, title, model, away}. A question that is being answered is still answered by the model it was put to.
- **Websites are kept out.** A page in a browser can send to 127.0.0.1; the server refuses every request and connection that names another page's origin (`api/own_pages.py`).
- **What a cloud model gets.** Choosing one stops a running task and whatever is being sent in the background, and only then changes the address; it empties the conversation; talks, goals and pictures recorded before that moment are not shown to it, nor are the titles of open windows. From then on it gets what every model gets: each screenshot, the words, and the output of its commands. Commands run on this computer, so a cloud model can read files with them as the local one can.
- **Words while it answers.** A sentence spoken while an answer is being written goes into that answer: it is cut off, the sentence is added, and the answer begins anew (`Cut` in the stream, `taken` in a check; at most 6 times). An action chosen before the sentence is not carried out. With `qwen4_live` the engine does it without a new request (`push` with `while_writing`, which does not wait for the engine's only place; the event `revised` tells with `said` how many sentences are in); with the others the shell sends the question again.
- **Reading ahead** (`qwen4_live` only): when the user begins to speak, the screen is taken and read. If it still looks the same when the sentence is over, the question goes without a picture.
- **Thousandths.** Gemini 3.5 Flash-Lite gives places from 0 to 1000 whatever it is told. What goes to it is rewritten to thousandths and its answer back to pixels, so the log, the clicks and the rules about private windows know pixels only.

`voice/check/brains_check.py` compares them: the same made-up sentences and drawn pages for each, nothing carried out on the computer. Two rounds of five tasks on 2026-12-24 (press a button; tick five boxes with a change of mind; turn pages one by one, with another end said on the way; read a total; type and search), medians:

| Model | Tasks right | Last word to first action | A word during a task to the next action | Five ticks | Turn to page 9 |
|---|---|---|---|---|---|
| Qwen4 | 10 of 10 | 2.7 s | 2.4 s | 13 s | 16 s |
| Qwen4, conversation kept open | 10 of 10 | 1.6 s | 2.2 s | 7 and 13 s | 18 s |
| DeepSeek | 10 of 10 | 2.4 s | 2.7 s | 14 s | 19 s |
| Gemini Helium | 10 of 10 | 5.3 s | 6.1 s | 28 and 53 s | 67 s |
| Gemini 3.5 Flash-Lite | 8 of 10 | 3.9 s | 3.5 s | not done, 34 s | 44 s, not done |

- The 1.0 s of silence that is waited for is in every number.
- The open conversation is faster only at the start, because the screen was read while the user spoke. A step inside a task takes as long as before.
- While the user speaks the shell starts nothing new, so with the quick models a word nearly always came between two steps (10 of 11); only slow answers were cut off in the middle.
- After the corrections that followed the review, one more round: the open conversation and DeepSeek 5 of 5 each, times as above. The open conversation alone, twenty tasks in one session: 20 of 20, 1.5 s to the first action from the first to the last; when the memory was shortened (about ten times) the longest answer took 3.6 s.
- Not covered: a real voice, a real screen with a cloud model, tasks with documents or commands (they were switched off here).
- Helium's answers took 3 to 18 s each; that is Google's service, not the shell.
- Flash-Lite: the conversion is right (30 of 30 with a short prompt, within 6 px). With the shell's long prompt it sees about 1 place in 10 forty pixels too high, always by the same amount, and then keeps clicking there. More thinking, a 16:9 frame or `detail: high` changed nothing (20 questions each).

### Where the time goes
**What the user feels**, from the last word to the first action, nothing running before (three voice sessions of 2026-12-24, medians):

| Part | Time | Whose |
|---|---|---|
| silence waited for before the sentence counts as ended (`PAUSE_S`, live_ears.py) | 1.0 s | ours |
| hearing the whole sentence once more | 0.14 s | computer |
| new picture | 0.76 s | mostly the computer |
| reading the question | 0.60 s | mostly the computer |
| writing the action | 0.12 s | computer |

Together about 2.6 s. While a task runs, the step that is under way comes on top.

Second voice session of 2026-12-24 (screen 3440x1440, picture 1920x804), medians from engine.log and journal.jsonl, 65 of 66 calls matched:

| Call | Whole | Picture | Reading | Writing |
|---|---|---|---|---|
| step, nothing new to see (13) | 0.59 s | 0 | 0.40 | 0.16 |
| step with a new picture (26) | 2.96 s | 1.92 | 0.70 | 0.24 |
| check, nothing new to see (18) | 0.86 s | 0 | 0.40 | 0.51 |
| check with a new picture (6) | 2.88 s | 1.48 | 0.80 | 0.79 |

So the known 0.6 s holds only while there is nothing new to see.

- **Limits of this computer.** The model is 19.8 GiB and the card has 16: 11.0 lie on the card, 8.5 in main memory. Main memory is 31 GB; with other programs open less than the engine's guard of 1 GB stayed free. In the first session requests then waited up to 23 s and two were stopped.
- **Our doing.** At 49000 to 53000 tokens the conversation is cut to about 28000, and about 25000 are read again: seven waits of 8 to 15 s in the two sessions. A faster computer shortens them, only another way of cutting removes them.
- **Not known.** One new picture took 0.29 s at the start of a session, about 0.75 s with fewer than five pictures in the conversation, and with 20 to 25 of them 1.2 s in the first session and 2.1 s in the second. Encoding borrows memory of the card, which fills as the conversation grows; that this is the reason is a guess. Basalt 0.11.0 says it handles the pictures of a conversation more cheaply; not tried.

**What could be done, worked out from the records only (nothing changed, no model was run for it):**

- *Think during the silence.* At the first short pause (0.25 s) the sentence is heard in full anyway. In 52 of 85 sentences that text was already the final one, 0.66 s (median) before the end was declared. Asking the model then, and holding its answer back until the 1 s is over, would save about 0.8 s in those. In 20 pauses the user went on; those answers would be thrown away. LiveKit and Deepgram do the same ("preemptive generation", "eager end of turn"). Shortening the 1 s instead cuts sentences: even with it 19 of 85 were followed by the next within 1.5 s.
- *Cut deeper.* A step adds about 2100 tokens with a picture and a check 800, so in steady work the cut came every 0.5 to 1.4 minutes. `evict_target_ratio` 0.50 -> 0.25 would, at the measured 2400 tokens a second, make of 13 waits of 11 s (134 s in the three sessions) 7 of about 5 s (31 s). Price: it remembers fewer of the earlier steps word for word; the summary and `recall_history` stay. `rollover_idle_ratio` 0.85 lies so close to the limit of 0.90 that it is hardly ever cut while nobody waits.

Both need a test with the model before they are believed.

## The hard evaluation (eval)
```
evaluate.py LABEL ids q4 -> engine (voice/run.py, one for all tasks), a frozen copy of mini/src in bench/_sky_src/LABEL, screen at 1920x1080
  one process for each task: attempt.py
     setup -> files in bench/ID, test Edge, Office, VS Code with a profile of its own
     words -> sky.py -> fenced_server.py (MiniSkydive's server; what its shell may do: outside()) -> model
                 ^------- each command, over loopback --------'
                 `-> desk.py: note and picture -> boundaries -> the hands of mini -> error or None back to the server
     check -> result.json; everything the task opened is closed
```
- A task (base.py) is a sentence, `setup`, `check` (names what is right in the true end state) and mostly `solve`, which proves without a screen that the check can be met. Untouched, every check must fail (prove.py).
- Out, in runtime/LABEL/ID: steps.jsonl (action, control under the pointer, window, error, time), NNN.jpg (screen before each action), events.jsonl, web.jsonl, texts.jsonl, pages, files, result.json. None of it is shown to the model.
- Refused by desk.py: windows of the programs in voice/protect.py, the user's folders and documents, the desktop, other programs on the task bar, the task manager, macros, new Office files outside the task, addresses that are not of the web. Every browser that is asked for is the test Edge (edge.py), whose profile is signed in to nobody. A document that is not the task's ends the task.
- Input by a person ends the run. Too little memory counts as environment, not as a failure.

## Tests
`bash test.sh` in Git Bash runs all of them side by side, 30 s, without a model. On 2026-12-25: voice 85, eval 99, mini 463 (1 skipped), all passed.
