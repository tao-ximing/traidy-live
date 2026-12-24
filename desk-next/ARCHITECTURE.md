# desk-next: a computer operated by voice

Four ways in, all on Windows:

| Start | What it is | Who decides | Leaves this computer |
|---|---|---|---|
| mini_voice.cmd | our MiniSkydive (../mini) with our own ears (v0.34, v0.36) | one of five, switched on the bar; the local Qwen4 to begin with | nothing with Qwen4; with a cloud model the screenshots and words since it was chosen |
| live_desktop.cmd | the lean shell (v0.27 to v0.33) | local Qwen4 on Basalt | nothing |
| sky_app.sh | the newest MiniSkydive with our own ears | DeepSeek | the whole screen, the recognized words |
| night/hard/ | the hard evaluation, 50 tasks | either of them | as above |

```
microphone -> live_ears.py / sky_ears.py -> words --+
screen --------------------------------- pictures --+-> model -> one action (JSON) -> boundaries -> mouse and keyboard
                                                    ^                                                    |
                                                    +------------ what is known about the action --------+
```

run.py `service(name, folder)` starts the local model on 127.0.0.1 and stops it. Models are named in config/models.yaml and found through the machine's registry.
Used from the neighbours: ../desk-agent (protected programs, takeover, test Edge, bar), ../miniskydive (its executor and voice session, with our changes on branch traidy-local), ../miniskydive-latest (unchanged). Test files are made in ../bench. Everything recorded goes to runtime/, which is not in git and holds pictures of the screen.

## v0.18 · real desktop runs
desktop_bench.py starts the local Q4 service and points the archived shell (../desk-agent/stream_agent.py) at it through BRAIN_URL and BRAIN_MODEL. old22 runs the archived bench.py unchanged into ../desk-agent/runtime/bench_q4_<label>. hard20 runs one shell attempt per case:

- 1–4, 17 sources and 9–12, 14–16, 19 boards: desktop_pages serves a fixture on a free 127.0.0.1 port and the runner opens it in the archived test Edge profile. Source pages record visits. A board page polls PNG frames from Board.render and posts mousedown/mouseup as click (under 8 normalized units of travel) or drag to Board.event, so the frozen graders see real pointer input. 19 stops after 75 s.
- 1, 5–8, 17 Office: a DispatchEx Excel or Word, visible, filled by the same setup and make_doc as the private runs. The runner reads the open documents back with the frozen graders, then discards them. The prompt asks the agent to leave documents open; a closed document grades as a failure with grade_error.
- Allowed processes per case: msedge.exe for pages and boards, plus excel.exe / winword.exe for Office.

Evidence: runtime/desktop/<label>/<case>/ holds result.json (prompt, answer, seen sources, board events, score, Office readback), session.json and agent.log from the shell, and its close-time eval PNGs.

## v0.19 · voice on the real desktop
desktop_bench.py voice LABEL starts the local Q4 service and runs ../desk-agent/voice_trial.py. Speech is synthesized offline (Windows, English), fed at real-time pace to voice_stream.py (sherpa-onnx streaming ASR on the CPU, so the GPU stays with the brain), which appends partial and final lines to the shell's inbox. The shell starts work on partial words, holds done, Enter and closing until the sentence is finished, and treats a finished sentence as the interrupt. Each case runs twice (final only, partial); every agent line is stamped with seconds since speech began. Evidence: ../desk-agent/runtime/voice_<label>/.

## v0.20 · 18 and 20 on the real desktop
18 and 20: desktop_flow.py starts the local Q4 service, the archived shell listening without a task, and feeds the frozen instruction text into the shell's inbox at the case's gap; the graders read Word through COM, the Calculator display through the shell's UIA reader, and the 18 folder tree from disk.

## v0.21 - MiniSkydive voice session
miniskydive_voice.py starts three processes: the local Qwen4 (32K), the MiniSkydive server (port 8790) and its floating bar (miniskydive/windows/miniskydive_win.py).
- Bar to server: 24 kHz microphone audio, 1280 px screenshots (`--edge` changes it for Qwen4), typed text. Server to bar: status, transcripts (partial and final), say text, commands to execute.
- Server: VAD, then SenseVoice. With no task running a sentence starts one. During a task, runtime.sort_speech asks the model over the same history and screen: ANSWER is shown and noted to the task, STEER is added to the goal before the next step, NEW replaces the task, STOP stops it, IGNORE does nothing. Unclear output counts as STEER. Bare stop words skip the model. The task goes on while the user speaks. The words so far are checked every few words (talk.unfinished): HOLD pauses the task until the sentence is sorted, GO does not. An action chosen before that is dropped if the request changed or it is over 1 s old.
- The option is agent.talk_while_working, off by default, so benchmark runs keep the upstream behaviour.
- Bar and panel are excluded from screen capture; clicks pass through the bar while a command runs. The bar has its own settings folder, because saved settings replace the server's model.
- Guard: before each click or key the bar asks permit_server in miniskydive_voice.py about the target window; unreachable means no. Opening an app is never gated. ALLOWED there lets voice sessions act in the user's browsers and Steam. The bar also watches for physical keys and mouse buttons (windows/hands.py) and stops the task.

## v0.22 - live model session
live_session.py keeps one model conversation open inside the engine process started by stream_server.py. Requests go to /v1/chat/completions on loopback with `"live_session"`:
- `open` (system, turns), `extend` (turns, read at once), `push` (text or image, may interrupt a reply), `act` (turns, think, json, on_frame, max_tokens, temperature; answers as SSE), `stop`, `close`.
- A turn is `{role, parts: [{text} | {image: base64}]}`. Only new turns are sent; the earlier ones stay read. The state only moves forward: a change to earlier history means a full re-read.
- An interrupted reply is closed with `# interrupted by new input`, and the model answers again with the new input in place.

MiniSkydive uses it through src/skydive_agent/llm/live_session.py when `llm.live_session = true` (off by default). Speech still becomes text first (SenseVoice). While the user speaks and no task runs, the current screen and partial words are read ahead. If the session fails, that request goes the ordinary way. A task in progress still captures after each action; it does not watch the screen while acting.

run.py `service(..., realtime=True)` sets `ram-reserve-mib: 1024` and `checkpoint-pool-mib: 1536`: the engine holds about 17 GB of a 31 GB machine, and below its default 2 GB reserve it delays or stops requests.

Benches, all writing under runtime/:
- live_tasks.py: six drawn tasks that keep changing and one with small text (Dense), with their own scoring; live_check.py and miniskydive_bench.py use them.
- miniskydive_bench.py LABEL --brain q4 [--live] [--no-wake] --only IDS: real mouse in the test Edge, typed instructions. `L<Task>` is a live task, `H<k>` a Hard20 board: desktop/miniskydive/LABEL. person_watch.py stops the run on real keyboard or mouse input; input made by programs is not counted.

## v0.23 - ordinary requests that keep what was read
run.py `service(..., steady=True)` starts stream_server.py with `--one-opening --media-cache` and one slot. steady.py renders a request without thinking as the low-effort prompt plus a closed think block, so an action and the check after it share everything up to the last tokens. The engine then reuses the prefix by itself; no session is kept. RAM settings are those of `realtime`.

Path of one step: screenshot (1280 px JPEG by default) and words -> /v1/chat/completions -> one GUI command -> executor -> `_settle` waits until the screen changed and stands still, 180 ms at most -> next screenshot. While the user speaks and no task runs, the current screenshot is sent for reading only; the request that follows starts with the same picture.

bench_guard.py is the only place that ends programs or closes documents after a desktop run; it compares with a snapshot taken before the run. Never-saved Office documents are copied to left_documents first.

## v0.26 - the open stream
Three things run at once and meet in one session (live_session.py, live_flow.py):
- ears: sound -> live_ears.py (own process; since v0.30 with live_asr.py -> llama-server, Confucius4-R2T2) -> JSON lines `{text, final}` -> `push`. Every 0.32 s the whole sentence so far is heard again and continued after the settled words; all of it afresh in the first 1.6 s, in a pause of 0.25 s and at the end. 1.0 s of silence ends a sentence. Unfinished words neither interrupt nor stay; a finished sentence interrupts thinking and is `pinned`.
- eyes: every changed screen -> `push(image, tag)`. While the model is busy only the newest waits.
- hands: `flow` (max_tokens, budget, temperature) -> SSE events: `text`, `thinking`, `revised` (forget the text so far), `idle`, and `end` with `seen` (tag of the newest screen it knew), `ms`, `tokens`, `rebuilt`.

The model answers each arrival with one JSON line (left_click, say, wait) or `think`. `stop` has its own connection.
Memory: all tokens stay in the KV cache and only new ones are read. Above 28000 tokens of pictures the old screens go, words and actions stay, and what is left is read again once.
live_check.py LABEL [--late] [--context N] drives this with live_tasks.py; events go to runtime/live_check/LABEL. It is a test driver, not yet a shell for the real desktop.

## v0.27 - the lean shell
live_ears.py (started before the engine, which plans with what is left of the card) -> `hear(text, whole)` -> Shell (live_shell.py) <-> one `flow` session. Shell -> world `shot()`, `do(Action) -> error | None`; -> with `--aloud` only: live_mouth.py `{"say"}` / `{"cut"}`; -> bar (desk-agent/talk_panel.py) through runtime/live_desktop/LABEL/ui.jsonl. Typed text and Stop come back through voice_inbox.jsonl.
- Idle, the shell takes no screenshots. The first words make it look; `done` or a stop makes it rest.
- Model answers, one JSON object each, enforced by the engine through SCHEMA (live_shell.py): left_click, double_click, right_click (coordinate, target), left_click_drag, type, key, scroll, open_app, open_url, say, wait, done, think.
- Worlds: `Drawn` (live_check.py) and `Desktop` (live_desktop.py: MiniSkydive's executor, the window check of miniskydive_voice.py; waits while a person uses the mouse or keyboard).
- Log: runtime/live_desktop/LABEL/events.jsonl.

## v0.31 - screens of the open stream, and the hard evaluation
`--screens always`: a frame every 50 ms while the screen changes; the model answers whenever nothing is owed. `--screens asked`: the shell asks for one answer per screen. Which one stays is open; the hard evaluation runs both.

Evaluation: all_night.py -> hard_run.py (seven tasks per engine, one conversation per task) -> runtime/hard/ROUND/TASK/ -> report.py.
- In: a task = sentence, setup (own files in `bench/`, own test Edge, own VS Code profile), check, sentences said later.
- Out per task: steps.jsonl (action, UI element, window, error, time), NNN.jpg (screen before each action), web.jsonl, texts.jsonl, pages/ (record.py), result.json (checks). report.py writes report.md, table.csv, candidates.json (action sequences that recur in different solved tasks). None of it is shown to the model.
- Boundaries: programs in protect.py, folders outside `bench/`, the desktop, web addresses only; documents not from `bench/` end the task. Input by a person ends the run. A lack of memory counts as environment, not as a failure.
- Since 06:26 on 2026-12-23 also: no macros, no saving of new Office files (Office proposes the user's OneDrive), and downloads of the test Edge go to `bench/downloads`. Results of round 1 and of the first nine tasks of round 2 were made before that. Each refusal is in steps.jsonl under `error`.

## v0.32 - three ways of deciding (on trial)
live_shell.MINDS, given to Shell as `mind`; the default `quick` is what v0.31 did. Only the hard evaluation offers the other two so far.
- `quick`: answers at once on everything seen and done (temperature 0).
- `now`: answers at once on the pinned words, the newest screen, the newest words after it and one line `State now. Your last action: ...; Window in front: ... Keyboard focus: ...`. Session `open` takes `only_now`; live_session.forget_the_past() drops the rest before each decision. The world may offer `where() -> str`.
- `think`: thinks up to 3000 tokens before every answer (`flow` takes `think`); the thoughts stay in the log. Thoughts that find no end are cut and an answer is asked for.
- `flow` also takes top_p and top_k. The event `turn` has `thought` (first 3000 characters).
The trials of `now` and `think` are over; both stay selectable in Shell, neither is used.

## v0.33 - what is known about an action (on trial)
After an action, the next message to the model carries one record made by programs: what was sent, the control that Windows reports at that spot just before (`unknown` when it gives no name), whether the screen differs from the one sent before (or `was not compared`), the window in front and the keyboard focus. None of it says that the action worked. `now` gets the same in its state line.
- desk_facts.py: controls (`Elements.ask(point|None, wait)`), `matching(name, windows, stem)`, `to_front(handle)`. No model.
- Desktop.do open_app: one open window of the app -> it comes to the front; several -> an error with their titles; none -> `start(name)`. `windows()` leaves out protected programs; hard_run gives only the task's own.
- World attributes read by Shell, both optional: `hit` (control under the last click), `started` (the last action really started something).
- Events: `waits` = the model spoke three times without acting and now waits for the user. `done` = the model said done, nothing else.
- hard_run.py `... quick old`: the shell of v0.32 (copy in runtime/hard/old_v032) under the same boundaries and the same rule for answering: who stops while speaking is answered, twice at most.

## v0.34 - our MiniSkydive: commands first
../mini is a copy of the newest MiniSkydive (upstream 71742ef, branch traidy). The original in ../miniskydive-latest stays unchanged. All changes are commits on that branch; ../desk/mini-patches holds them one by one, in order, and `git apply -R` takes one back.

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
- **Voice:** a sentence during a task joins its goal and is seen before the next step; actions chosen before it are not carried out. "停", "等一下", "stop" stops as soon as the word is heard. If the sentence goes on ("等一下再发给他"), the stopped task is taken up again with that sentence added. An action that was chosen but not carried out is told as "still to be done". Sentences are started one after the other, so two at once never become two tasks. Up to 1.1 s of speech the recognizer is told of the short words (sky_ears.SHORT_WORDS; night/short_words.py measures it). "继续" takes a stopped task up again; "停" with nothing running does nothing. It no longer acts because the screen changed or on half a sentence.
- **Log** (context/journal.py): `<session>/journal.jsonl`, one line per event: `n`, `t`, `kind`, data, `prev` (hash of the line before). Kinds: the start with versions and settings, words heard, every model call with its text, time, tokens and cost (0 for the local model), every command with its whole output, files kept and changed, actions with their result, window and person events. Keys and pictures are left out; pictures are files beside it. Read it with `python -m skydive_agent.context.journal FILE --read`.
- **Local engine:** a connection that hangs is given up after 3 s and tried again, three times. Upstream waited 10 s and ended the task.
- **Screen:** upstream took the first monitor of the list, which may be the side screen; ours takes the one Windows calls primary, as the clicks do. The picture shows only that one. Windows on another screen are named to the model in every message (only to a model on this computer, as titles are private); `open_app` with such a title brings the window over; a name that nothing has fails at once and (again only for a model on this computer) names the open windows. A window that `open_app` or a `start` command opens elsewhere is moved to the main screen; the user's other windows stay where they are (actions/windows_seen.py).

mini_voice.py starts, in this order, the server with our ears (mini_serve.py, a free port), the engine (window 65536), and MiniSkydive's bar; ✕ on the bar ends all of it. mini_serve.py checks every click and key against ../desk-agent/protect.py: chats, mail, notes, the AI apps and terminals are not operated, browsers and Steam are. Commands are checked by their words only (`forbidden`): the files of private programs, passwords and browser profiles, disks, accounts, protection, and deleting whole folders for good. A script that puts such a path together is not caught. Everything is in runtime/voice.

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

`night/brains_check.py` compares them: the same made-up sentences and drawn pages for each, nothing carried out on the computer. Two rounds of five tasks on 2026-12-24 (press a button; tick five boxes with a change of mind; turn pages one by one, with another end said on the way; read a total; type and search), medians:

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

## Tables as text (trial, not connected)
A world with `tables = True` gets two more actions (live_shell.SYSTEM_TABLES, SCHEMA_TABLES): `read` {sheet, range} and `write` {sheet, cell, rows}. After either the world keeps the result in `got`, and the shell passes it on as the next message; a write names every cell that changed, before and after. `write` waits, like `type`, until the user has finished the sentence. No world has `tables` today; the in-memory workbook of the trial is in git (see the end).

## Beside the hard evaluation
- night/hard/at_1080.py LABEL ids: hard_run with the screen at 1920x1080, old size put back at the end.
- night/hard/sky_run.py LABEL ids: hard_run with MiniSkydive's server (started by sky_serve.py in MiniSkydive's python) in place of our shell and model. Its actions come back over local HTTP and go through Desk.do. Same results, plus usage.jsonl and server.log. Sends the whole live screen to DeepSeek; needs DEEPSEEK_API_KEY.
- night/hard/sky_new.py LABEL ids: the same with the newest MiniSkydive (../miniskydive-latest) at 1920x1080, its shell on. Flow: hard_run → its server (sky_new_serve.py, one for each task) → every action over local HTTP to Desk.do for the boundaries → carried out by its own executor. Shell commands run in its server, filtered by `outside`, with the Python in ../bench/_sky_py. Per task: ID.usage.jsonl (model calls and commands), ID.runs (its own history), ID.server.log. The screen and what the shell prints go to DeepSeek. With a third argument q4 it starts the local Qwen4 once for the whole run (window 65536), uses ../mini in place of the original, and nothing goes to the cloud. ../mini is our copy of ../miniskydive-latest (branch traidy, run with the original's .venv); the original stays unchanged.
- sky_app.sh, sky_ears.py: microphone (MiniSkydive's window, 24 kHz) -> its server, resampled to 16 kHz -> `Vad` (rules of live_ears.listen; the sentence so far as `speech_partial`, whole as `speech_end`) -> `Asr` (live_asr.Sentence -> llama-server) -> text to MiniSkydive's agent -> DeepSeek. No boundaries of ours: it can reach every window and file.
- night/hard/prove.py excel,docs [ids], prove_web.py: every task must fail untouched and pass when solved. voice.py speaks the sentences into runtime/hard_audio, look.py prints one attempt, report.py makes the table of a round.
- live_session.py works with `q4` only: it writes Qwen's conversation format and calls inside Basalt 0.7.3.

## Tests
Each project has its own Python; run each line inside its folder.

| Folder | Command | On 2026-12-24 |
|---|---|---|
| desk-next | `python -m pytest` with Anaconda's Python | 217 passed |
| mini | `bash ../desk/mini-patches/test.sh` (one process for each file, 35 s) | 463 passed, 1 skipped |
| desk-agent | `python -m pytest tests` with Python 3.13 | 104 passed |
| miniskydive-latest | `.venv/Scripts/python.exe -m pytest` | 159 passed, 1 skipped |
| miniskydive | `PYTHONPATH=src ../miniskydive-latest/.venv/Scripts/python.exe -m pytest` (its own .venv has no pytest) | 168 passed, 4 failed |

The 4 failures are older than the cleanup: a bash heredoc run by cmd, a `/runs` path compared in Unix style, an MCP subprocess that needs more than its 10 s, and an installer that was never built.

## Test Edge
../desk-agent/test_browser.py owns the profile ../desk-agent/runtime/edge-test-profile. `prepare()` runs before every start by test_browser.py and hard_run.py: a new profile signs in to the Windows account by itself on its first start, so it is started out of sight until two starts in a row end signed out, and refused otherwise. `signed-out` in the profile marks that this is done.

## Removed on 2026-12-24
The private Qt and Win32 surfaces (v0 to v0.8), Hard20 in memory, the streaming experiments v0.11 to v0.16, the Luanti and mahjong tests, the first night run and the finished one-off trials beside the hard evaluation. Code and the old text of this file: `git show before-cleanup-2026-12-24:PATH`. Their results stay in runtime/, their conclusions in CHANGELOG.md and 踩坑记录.md. stream_server.py still answers the v0.16 side channel (continuation.py), but nothing here calls it any more.
