# Structure: a computer operated by voice

One repository. What runs is `voice` and `mini`, and `qura` in place of mini's loop when Gemini Live is chosen; nothing in `eval` is needed for it.

```
start.cmd -> voice/mini_voice.py
               |-- 1. voice/mini_serve.py    server: ears, boundaries, and the agent from mini/src     (Python: mini/.venv)
               |        microphone -> sky_ears.py, live_ears.py, live_asr.py (Confucius on llama-server) -> words --+
               |        screen ------------------------------------------------------------------------ pictures --+-> model -> one action or command
               |                                                                                     protect.py: may this window be touched? -> mouse, keys
               |-- 2. voice/run.py           engine: the local Qwen4 (stream_server.py, steady.py, live_session.py in Basalt's Python),
               |                             or only the small Holo (llama-server), or none: by the model it is started with
               `-- 3. mini/windows           the bar with the two columns and the model button           (Python: mini/.venv)
```

| Folder | What it is |
|---|---|
| voice | start, ears, engine, list of models (brains.py), boundaries (protect.py). `check` compares models and ears with made-up speech, `runtime` holds the records (not in git, with pictures of the screen) |
| voice/.venv | the Python that the model's commands get (Word, Excel, PowerPoint), apart from the user's own; not in git |
| mini | our MiniSkydive (upstream 71742ef): the agent, its commands, mouse and keys, the bar. CHANGES.md says what differs, `patches` has the changes one by one. `app` is upstream's Mac app, unchanged |
| qura | another way of working, after Qura: one model hears, sees and operates by itself. It uses modules of mini, never the other way round: mini has one socket for it (`skydive_session.OPERATORS`), and voice/mini_serve.py plugs it in. Its README says which file does what |
| eval | the hard evaluation with its 50 tasks. It uses modules of voice and mini, never the other way round |

With Qwen4 nothing leaves this computer; with a cloud model the screenshots and words since it was chosen do, and with Gemini Live the sound too, all the time. Models are named in voice/config/models.yaml and found through the machine's registry.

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
- **The same action again** (agent/repeats.py; off, `repeat_hold_ms = 4000` in mini/config.toml switches it on): the picture after an action is taken after 0.18 s, and on a slow page the model then does the same once more. When it wants to, and the screen has not answered the first one yet, the second waits until 4 s after the first. If the screen changes meanwhile, it is left out with the rest of that answer, and the model gets the new picture. Not an answer: the clicked button lighting up, a turning wheel, less than 0.5 % of the picture. A row of the same action waits only once, unless an answer has come late in it. Not held: `scroll`, `move`, `wait`, words and drawing. Limits: something else that moves on the screen can pass for the answer, and a second click a little beside the first is not held.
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
- **Words while it answers.** A sentence spoken while an answer is being written goes into that answer: it is cut off, the sentence is added, and the answer begins anew (`Cut` in the stream, `taken` in a check; at most 6 times). An action chosen before the sentence is not carried out, nor is the rest of that answer: "done" and "it is cast" would not be true. The next step is asked for at once, without a check. With `qwen4_live` the engine does it without a new request (`push` with `while_writing`, which does not wait for the engine's only place; the event `revised` tells with `said` how many sentences are in); with the others the shell sends the question again.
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

### A model that operates by itself: Gemini Live (v0.38, folder `qura` since v0.40)
An experiment, set aside by the user on 2026-12-25; the code stays and is used only when it is chosen (踩坑记录.md, section 26). Run three times for real in Dota 2 (below): twice it missed; since places are found by the second model it hit, but was slow. Not run for real since it was made quicker. The way of working is Qura's (github.com/buuzzy/Qura 5cf7495, for the Mac): one model hears, sees and acts over an open line, a second one thinks when it is asked.

```
microphone, screen, typed words --> gemini_line.py ==open line== gemini-4-live
                                        |  calls                      ^ results, what has changed in the window, a picture
                                        v                             |
              operator_bridge.py --> live_operator.py --> operator_hands.py --> _wire_executor (protect.py) --> mouse, keys
                 think, where is it? (operator_aim.py), |     ^
                 is it done?                            v     +-- windows_text.py: the front window as text (UI Automation)
                                    adviser.py -> gemini-4-helium
```

- **It takes the place of the runtime's loop.** `qura/plug.py` gives mini the way of working for the dialect `gemini_operator`; a session of such a model sends sound, pictures and typed words to `OperatorBridge` and not to `runtime.py`, and lends it (`Shell`) the screen, the hands, commands, tasks and the log; there is no fast call, no check and no recognizer. Shared with the other models: the bar, mouse and keys, protect.py, the check of commands, the copies of files, the log.
- **Answer, act or think?** Only the model decides, by its instructions (operator_words.py). Tools: `desktop_act` {action, target, text, keys, nth, destination, value, ms, direction, amount}, `think` {question}, `run_command` {command}, `finish_task` {status, summary}.
- **Finding.** `target` is the name of a control in the window's text; names are compared without letters for the keyboard, dots and width. One that only resembles it is offered, never clicked. Several with one name need `nth`. 
- **Finding what has no name** (operator_aim.py; games, icons, pictures). The live model only says what it wants. gemini-4-helium (`thinker`, voice/brains.py) gets the picture (1920 wide), that description, the user's wish and the window's title, and answers {what, found, x, y, risk}, 0 to 1000 of the picture. Not found, no answer within 15 s, or another window in front by then: nothing is clicked, and the model is told why. `risk` (it would send, delete or cost real money) is asked first. The result tells what was found. A place without a description is refused. Only when no `thinker` is set does the live model give `x`, `y`, `x2`, `y2` itself.
- **Places are remembered** (operator_places.py), by window and description, for as long as the program runs. If the bit of the picture around the place still looks the same (correlation of brightness 0.92 or more), it is clicked without asking again; `risk` stays with it. In pictures of the third run the same button had 0.97 to 1.00 for most, 0.73 to 0.95 for see-through ones, another screen at the same place 0.34 and less, once 0.78. Not remembered: descriptions whose meaning changes ("the second one", "this", "it").
- **The picture after a click** has a red cross where it landed, as the other models get it, and goes to the model before the result.
- **Is it done?** `finish_task completed` after a step that only the picture can prove (`visual`) is held against the picture by the same second model: {why, done}. Refused twice at most; without a verdict the live model is believed. Not checked when nothing was looked for in the picture during the task: keys cannot miss, and a check takes 3 to 5 s.
- **When Google's spending cap is reached** (HTTP 429 that names it) nothing is tried again: the user is told on the bar, and the model is told to use keys and names or to give up.
- **Result:** {status, observation, detail, window, text}. The window is read every 90 ms until it has been quiet for 0.28 s, 0.75 s when nothing changes at all, at most 3.2 s. After a key in a window without text only a new, different picture is waited for, 0.75 s at most; and only 0.06 s when the next call is a key as well, in the same message or in one that is here already. `text` holds only the lines that are new (+) or gone (-) if the model knows the window, else all of it (3000 letters, `inspect` 6000). `observation`: changed, focused, satisfied, visual (only the picture can tell), unchanged, failed, ask.
- **Several calls in one message** are done in order; the first that comes to nothing, or that brings another window, ends the row. The same step is refused after it was without effect twice. `finish_task completed` is refused once when the last step failed. A model that falls silent during a task is reminded after 4.5 s, six times at most.
- **Asked first** (operator_rules.py): sending, deleting, buying, by the names of controls (Chinese and English), by keys (Enter beside a button for sending, also when it cannot be read where the cursor is; Delete, Shift+Delete), by dialogs that only say OK, and by commands. Such a step is held until the user has spoken or typed again; a plain no keeps it held; a yes is good once. **Not caught:** a control without a name, clicked by its place, and names in other languages; there only the instructions hold, and `risk` for what was found in the picture.
- **Private windows** are neither read nor operated (`may_read`, which mini_serve.py hands to plug.py). They are still in the picture when they are on the screen, as with every cloud model. Passwords are neither read nor typed.
- **Stopping:** "停", Esc, the stop button, or the user's own click, wheel or key anywhere but on our bar (windows_takeover.py; Raw Input tells which device a press came from, ours come from none). Afterwards every call is refused until the user speaks. Known gap: some touchpads name no device.
- **Typed words** go with the text of the window, so the first step need not look first. For spoken words that is not possible yet; the model gets the text with its first result.
- **The line** is opened with the first sound or word, and again when it breaks (with the service's handle, so the conversation goes on); after a break in the middle of a step the result is told in words. Without sound the service hangs up after 120 s and the line stays closed until it is needed. After four attempts in vain (a line that breaks within 5 s is one, too) the user is told, and sound alone does not try again for 60 s.
- **Memory:** the service reads, and bills, all it remembers with every step. Above 16000 tokens it is cut to 8000.
- **Answers** are shown in the right column, not spoken. The service can answer only in sound; that is paid for, too.
- **Log:** `live.open`, `live.closed`, `live.answered` {ms}, `live.nudge`, `operator.call` {name, args, answer, ms}, `operator.held`, `operator.allowed`, `operator.takeover`, `operator.stopped`, `operator.end`, `operator.find` {what, words, found, x, y, seen, risk, by, remembered, ms}, `operator.check` {done, why}, and `model.call` with `call` `live`, `think`, `find` or `check`, tokens by kind, and cost. Pictures lie in `frames/`: `found` (the cross is where the second model saw it), `clicked` (after the click), `checked`.
- **Start:** `start.cmd --brain gemini-live` loads neither the engine nor the recognizer (`mini_serve.py --no-ears`, qura/no_ears.py); the button then offers no local model. Started with Qwen4, the button offers it like the others.

Tried on 2026-12-25 with a made-up page as text, no screen and no sound: first call after 0.35 s, each further one after about 0.31 s, five of five right. One question to gemini-3.8-flash took 4.4 s. 

**First real run, Dota 2, 2026-12-25** (3440x1440, no readable text, 20 clicks): a click is out 12 to 21 ms after it was decided, then 0.9 s go by watching for its result, then the model takes 1.2 s (median, 0.7 to 6.3): about 2 s for a step. Four tasks were reported as completed; after three of them the user said it was not so. By the log it cost about $0.75 in two minutes, because the memory grew to 70000 tokens; the limit came afterwards and has not been tried in a real run. No pictures were kept then, so it cannot be seen what it clicked.

**Second real run** (the same menu, screen set to 1920x1080, four minutes, about $1.04 by the log): it still missed the label 英雄 and opened Troll Warlord instead of Invoker. It did set the level to 30, by a command in the chat of the game. Asked for a combo it only talked and began nothing.

**Third real run** (Dota 2, 1920x1080, places found by gemini-4-helium, 3.5 minutes, 2026-12-25): it opened the heroes, Invoker, the demo, set the level to 30, opened the shop and found Aghanim's Scepter; in the kept pictures every cross lies on the right thing. Then Google's spending cap stopped the second model, and the task ended as failed, as it should. The scepter was not bought: a left click only selects it. A false "completed" was refused by the check. Told only to look for Invoker, it clicked all the same.

| Where the time went | number | median | together |
|---|---|---|---|
| answers of the live model | 35 | 0.95 s | 56 s |
| finding a place | 10 | 3.8 s | 40 s |
| holding "completed" against the picture | 5 | 3.6 s | 19 s |
| keys | 14 | 0.88 s | 12 s |

**Made quicker after that:** shorter waits between keys, no check after keys alone, places remembered (above). Measured with a made-up window that gets a new picture every 0.6 s: four keys, each in a message of its own, go out within 0.18 s (2.6 s in the run) and are all answered after 1.0 s (3.5 s). Worked out from the log, the third run would have been some 18 s shorter; not run for real. A first search still takes Helium 3 to 6 s, and a click is still watched for 0.75 s, because screens fade in.

**Why it missed the first two times.** Qwen4 and DeepSeek get the picture 1920 wide and a red cross where the last click landed. Gemini Live got it 1280 wide and no cross; that was our doing. But the larger picture helps it with text only, not with faces. Real pages as pictures, ten targets each, the true places read from the page (github.com/python/cpython and the heroes on dota2.com, 2026-12-25, one run; `program`: with the instructions the program gives these models):

| | small buttons, 1920 | small buttons, 3440 | faces of heroes, 1920 | time |
|---|---|---|---|---|
| gemini-4-live, sent 1280 | 7 | | 4 | 0.7 s |
| gemini-4-live, sent 1920 | 10 | 5 | 5 | 0.7 s |
| gemini-3.8-flash | 10, 9 | 8, 7 | 10, 10 | 3 to 9 s |
| gemini-3.5-flash-lite | 9, 8 | 4, 5 | 5, 4 | 1.3 s |
| qwen4-basalt (program) | 9 | 5 | 4 | 0.3 s |
| deepseek-flash (program) | 10 | 9 | 7 | 1.7 to 2.1 s |

So all of them hit small text at 1920, and of these only gemini-3.8-flash knows the faces. (Asked for pixels without the program's instructions, Qwen4 and DeepSeek hit almost nothing: such a test says nothing about them.)

**Which second model.** The user asked for the quicker one of Gemini 4 Helium and Hydrogen (2026-12-25, the program's own request, the same pages, in turns, 6 each): Helium 3.8 s, Hydrogen 4.0 s, both 6 of 6 (with a first round 8 of 8). That is nearly a draw. gemini-3.8-flash took 7.8 s in the first round (2 answers), 3 to 5 s an hour before. `MINIMAL` thinking made Helium no quicker.

**The whole way, still with gemini-3.8-flash**, with the real services, on the same pages; the clicks were only noted, the mouse was not used: faces 10 of 10, small buttons 9 of 10, no wrong click; the tenth time the live model did not act at all. From the words to the click 2.8 to 10 s, median about 4. The live model often tells a wrong row or side ("first row, far right" for the middle of the fourth); the finder is told to go by the name. The game itself came afterwards: the third real run, above.

**Earlier, on a drawn menu** of the same size (one run each, 6 to 10 targets; it was too easy, its result did not hold in the game): gemini-4-live gets about 250 tokens out of a picture, 540 with high resolution, whether it is sent 1280, 1920 or 2560 wide; it hit 3 to 5 of 6 and 8 of 10, and was off by one or two labels in the top row. A picture that is sent larger did not help it clearly there.

| | hit | time |
|---|---|---|
| gemini-4-live, 1920 | 5/6, 8/10 | 0.6 s |
| gemini-3.8-flash, 1920 and 1280 | 6/6, 10/10 | 3.8 s, 2.9 s |
| gemini-helium, 1920 | 10/10 | 3.5 s |
| gemini-3.5-flash-lite, 1920 | 6/10, 8/10 | 1.2 s |
| deepseek-flash, 1920 | 7/10 | 3.6 s |
| text recognition of Windows (zh-Hans-CN), full size | all 8 labels of the top row and the button; not the names on coloured cards | 0.04 s |

A smaller screen does help gemini-4-live: the same menu as a game draws it at 1920x1080 was hit 10/10 and 10/10, at 3440x1440 in the same run 7/10 and 9/10 (the user's idea).

### A small local model that finds words: Holo (v0.39)
An experiment, too, set aside on 2026-12-25 before it was run for real; the code stays and is used only when it is chosen (踩坑记录.md, section 26). Holo-3.1-4B (Q8, llama.cpp, 5.8 GB on the graphics card) does nothing but say where words stand in the picture. What decides stays the same.

| Start with `--brain` | decides | finds words | finds portraits and icons | checks "done" |
|---|---|---|---|---|
| deepseek+holo, helium+holo | DeepSeek, Gemini 4 Helium | itself, held against Holo | itself | itself |
| live+holo+helium | Gemini Live | Holo, else Helium | Helium | Helium |
| live+holo | Gemini Live | itself, held against Holo | itself | nobody |

- **Start.** Any of the four loads the ears and Holo; the button on the bar then offers all cloud models, with Holo and without, so that they can be compared without a new start. In the list of models `pointer` is Holo's address; it must be on this computer, because every picture goes there.
- **The words come from the model that decides:** `click 470 30 "Heroes"` (runtime.py: `pointing.note` in the question; parser.py), `desktop_act` {words, x, y} with Gemini Live, where the words also stand for a missing `target`. No words, no Holo: portraits and icons it knows worse than the others.
- **Which place is taken** (agent/pointing.py). Both within half the width of the words and 14 px of height: the deciding model's own. Else the words are read again at the places, by Holo in a piece cut out as wide as they are, and the place is taken where they stand: first the own one, or first Holo's where the two are so near that one piece shows both. Where they stand at neither, the own place stays; without an own place (live+holo+helium) Helium is asked. So Holo never moves a click to a place where the words have not been read.
- **Read ahead** (llm/pointer.py). When the deciding model is asked, Holo begins to read the same picture (0.5 to 0.7 s); the question then takes 0.17 s, each reading again 0.1 s. The picture is the one without the red cross. With Gemini Live it is read when the user stops speaking and after each row of steps, only in windows without readable text; a place found in it counts only if it still looks the same in the newest picture.
- **Asked first:** `words` count like the name of a control (send, delete, buy).
- **When Holo does not answer** within 6 s, the click goes to the own place.
- **Log:** `pointer.place` {words, picture, own, found, by: both, own, found or neither, read, ms}, `pointer.none` {words, own, error, ms}; `operator.find` has `words` and `by`: memory, words, looks or own.

Measured on 2026-12-25 on this computer (own program, Holo as the launcher starts it):

| | right |
|---|---|
| English words, 10 each on a public page, 1920 and 3440 wide; 10 keys of a drawn calculator | 30 of 30 |
| the same with an own place that is 40 px too low, 100 px too far left or on another button | 90 of 90 (89 before the rule for two near places, made because of that one) |
| **Chinese words:** ten kinds of fruit, 24 px, two pages | 10 to 11 of 20 |
| a drawn game menu, 20 px, 20 labels | 14 to 15 of 20 |
| a drawn Office ribbon, 15 px, 16 Chinese and 4 English labels | 18 of 20 |

It takes another word of the same kind (橙子 → 草莓); five ways of asking changed nothing. Reading the place again caught this each time in the whole program: with DeepSeek on drawn pages 5 of 5 tasks, 16 clicks, all with words, none wrong, where Holo had pointed wrongly 3 times. On these pages DeepSeek alone was right as well, and as quick.

The other three, very briefly, with the real services (2026-12-25; typed words, pictures of public pages, clicks only noted; helium+holo spoken, on drawn pages):

| | things with words | portrait | from the words to the click |
|---|---|---|---|
| live+holo+helium | 3 of 3 | 1 of 1 (Helium) | 1.0 to 2.1 s, portrait 5.3 s |
| live+holo | 3 of 3 | 0 of 2 (once beside it, once no action within 13 s, not looked into) | 0.7 to 2.2 s |
| helium+holo | 2 of 2 tasks, 3 clicks | not tried | an answer of Helium takes 3 to 11 s |

**What Holo does not change: with DeepSeek or Helium every step is still asked for.** In the user's run with DeepSeek alone (Dota 2, 16:00 to 16:08) tasks ran for 392 s; 61 actions took DeepSeek 99 s and 29 checks 170 s, together about seven tenths of it. Of 31 answers that moved the mouse or pressed keys 28 did so once. The user had meant another division: Holo as the quick hands in the place of Gemini Live, DeepSeek thinking in the place of Helium. Holo cannot decide by itself (4B with the steps given by Gemini 5 of 10 tasks, 9B alone 6 of 18); what comes nearest is that DeepSeek writes several steps at once, by the words on the things, and Holo finds each in the new picture without asking again. Not built, and no longer wanted.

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
- **Other programs (measured 2026-12-29).** voice/check/replay.py plays recorded sessions again on a quiet computer. The same 65 calls then take 62 to 74 s instead of 160, a new picture 0.41 s instead of 1.9, and reading the conversation anew after a cut 2.2 to 3.8 s instead of 8 to 15. A program that only holds 2 GB of video memory makes a step with a picture take 1.6 to 1.9 s instead of 1.0 to 1.1; one that only keeps the card busy changes nothing. Windows then pages the engine's memory out; that this is the way is a guess. Leaving more room (`BASALT_VRAM_RESERVE_MIB=2700`) did not help beside such a program (1.8 s) and costs time without one (1.3 s). While the user happened to open other programs during a replay, the same pictures took 3.9 to 4.0 s instead of 0.5, and one reading of the conversation 10.6 s: as slow as that evening. What of it is video memory, main memory or the processor is not known.
- **Not so:** that a new picture takes longer the more pictures the conversation holds. On the quiet computer it is 0.54 s with up to 6 and 0.45 s with 15 or more.

**What could be done, worked out from the records only (nothing changed, no model was run for it):**

- *Think during the silence.* At the first short pause (0.25 s) the sentence is heard in full anyway. In 52 of 85 sentences that text was already the final one, 0.66 s (median) before the end was declared. Asking the model then, and holding its answer back until the 1 s is over, would save about 0.8 s in those. In 20 pauses the user went on; those answers would be thrown away. LiveKit and Deepgram do the same ("preemptive generation", "eager end of turn"). Shortening the 1 s instead cuts sentences: even with it 19 of 85 were followed by the next within 1.5 s.
It needs a test with the model before it is believed.

**Tried on 2026-12-29 and not switched on** (two recorded sessions, 137 calls, each played twice; the lines were set beforehand):

| Basalt 0.7.3 | total | rereading during tasks | written by the check |
|---|---|---|---|
| as in use | 157 s | 18 s | 6,600 tokens |
| old pictures small | 153 s | 6 s | 8,900 |

- *Old pictures small* (`old_picture_edge` 448, `full_pictures` 2, cut at 0.5 down to 0.3): when the history is cut, all pictures but the last two become 448 wide, a twentieth of the tokens, and it is cut earlier, mostly between tasks. Lines: half the seconds of rereading and 10 % less in total. Reached: 68 % and 2 %. The two sessions differ, both times: 13 % less in one, 12 % more in the other, where the check wrote more than a third more. All rereading is only 12 % of the time on a quiet computer. It stays in the code, switched off (`old_picture_edge = 0`). Whether its answers are as good was not judged. Whether it helps more while other programs slow the engine was not measured.
- *Basalt 0.11.0*: line 25 % less for a new picture with 15 or more in the history; reached 8 % (457 -> 422 ms; measured before the replay sent the right pictures for the 12 calls that had several, which are not in this figure). `BASALT_DIR` starts it, with the CUDA files of 0.7.3 on PATH.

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
`bash test.sh` in Git Bash runs all of them side by side, 20 to 30 s, without a model. On 2026-12-29: voice 96, eval 105, mini 549 (1 skipped), qura 150, all passed.
