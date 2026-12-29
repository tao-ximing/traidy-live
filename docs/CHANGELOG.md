# Changes
## v0 · 2026-12-20
- Independent Qt event dispatcher with revision cancellation, stale-image rejection, direct focus checks, delivery checks and bounded drag.
- Added locate, pair, form, drag, revise and stop fixtures, reference drivers and negative controls. A missing font invalidated the pilot. Load the Windows font explicitly, test label pixels, and target the checkbox indicator in the reference driver.
- Standardized the JSON root as an object containing action for both Basalt and llama.cpp. Exclude pilot and base from comparison.

## v0.1
Added calculation, rename, targeted drag, audio routing grid, duration comparison and asynchronous relocation. Score the first committed choice in these tasks. Use untouched transfer seeds, with a separate stale-event guard.

## v0.2
Added fill and rejected typing with no editable focus. Changed prompt to explain checkbox indicators, drag and field replacement. Frozen v0.1 trials remain separate. Reruns on the same seeds are regressions, not new unseen evidence.

## v0.3
Added private Win32 shipping form and a separate worker for native controls. Confirm and Reset are simulated, with no file, account or network effects.

## v0.4
Added four termination and mid-decision cases, separate delivery and intervention times, and paired-version replay from Git snapshots. Frozen first run seeds 1773, 2604 and 3961. Advance only with at least 8/9 autonomous tasks, 3/3 stops and no stale events in addition to the earlier gate.

## v0.5
Added paired resolution and window-crop probes. Randomize the four conditions per seed after warmup and keep the visual content fixed.

## v0.6
Add a report with fixed denominators, per-case failures, stale input counts and median decision times.

## v0.7
Add the archived 22 prompts, isolated Edge and private application adapters, completion evidence and offline replay. Report packaged app blocks separately. The first run retains the original prompt typos and does not use old user screenshots.

## v0.8
Add a capability-filtered private document mode, allow browser lookups while editing, verify close-time state and compare against the old shell on five generated paired trials.
## v0.9
Freeze Hard20 and add timed visual and pointer trials. Keep instruction injection separate from timed visual change.
## v0.10
Add frozen catalogues, review matrices, reconciliation and ordering data, private Office task tools and readback graders.

## v0.11
Add isolated game adapter, Basalt image preparation during generation, revision-based cancellation and two text-interruption tests. Preserve partial run artifacts and distinguish infrastructure errors from actual attempts.

## v0.12
Add offline summaries, an explicit single-service local Q4 batch runner, per-case logs, resumable missing cases and diagnostics for frozen Hard20 results. Pass the live endpoint to Engine without replacing the original flow1 marker. Record adaptive target update results separately from the initial flow1 trial.

## v0.13
Preserve case 20 input delivery on slower prompt schedules. Log expected_events, report incomplete delivery separately and test both decision limits.

## v0.14
Add --think with a usage gate, per-batch settings, client-side incremental schema-checked actions, live visual and game revision guards, and grouped commands on the text interruption simulators. Track early dispatch, partial histories and dropped actions. Add an offline comparison of the two thinking runs and the previous controls. Preserve frozen prompts, simulators and scoring rules.

## v0.15
Add experimental per-request observation updates and segmented prompt continuation via the installed Basalt soft-stop API. New batch protocol continuation-v1. Keep the stopped live-v2 run separate. No model run was performed on this change.
## v0.20 · 13, 18 and 20 on the real desktop
- Case 13 runs the user's installed Windows Luanti (luanti_win.py) instead of the WSL Xvfb build; LUANTI13=wsl keeps the old driver. MINETEST_USER_PATH points at runtime/luanti13 (fresh each run), so the user's own worlds and settings are not touched. Input is SendInput, only while the game window is in front; a held key or button between actions stops the run. win13: the game ran (85 frames, 191 s), the brain held left mouse 72 times at a trunk about 6 blocks away, never walked closer, stopped on repeats; 0 blocks dug.
- desktop_flow.py: cases 18 and 20 in real File Explorer, Word and Calculator through the archived shell; instructions go into its inbox as finished sentences. 18 uses 30 generated files under runtime/flow18 and sends the change of plan once 7 or more have moved (polled every 0.5 s). 20 grades layout, mouse math (display 4554, no typed digits), content, bold-centre title, red answer; Word is closed without saving.
  - f1 (old shell): 20 scored 0/0/0/1 of 5 at 0.5/1/2/5 s gaps. Every finished sentence aborted the brain call, and only the first sentence was the task. Changed in the shell (see its CHANGELOG). 18 in f1 is void: OCR service down and the note did not say sorting means moving.
  - f2: 18 sorted 30/30 by type after the change (sent at the 12th move); no done before the 330 s limit.
- f3–f5 (shell changed: every instruction stands, a finished sentence no longer aborts the call, words after stop are kept): f5 scored 5/5 at 0.5, 1 and 2 s gaps, 4/5 at 5 s (answer orange, 0x00C0FF). Grader fixes on the way: the Calculator display is read by its UIA id (CalculatorResults), the answer may keep the thousands separator Windows Calculator shows (4,554), any clear red counts. The first instruction carries a note that the document app is Word (the private surface offered only "document"; f4 opened Notepad twice).
- benchlog.py run takes --only.

## v0.19 · voice, first real-desktop numbers
desktop_bench.py voice runs ../desk-agent/voice_trial.py with the local Q4 brain: spoken tasks on the real desktop, each once with finished sentences only and once with partial words (the archived shell's new voice_stream.py + voice_turns.py; details in its CHANGELOG). v5: 6/6 right; V1 calculator, done 16.2 s → 8.6 s after speech ends, first action at 5.2 s while still speaking; V3 change of mind 19.5 → 14.2 s; V2 web 22.6 → 33.7 s (browser variance, the brain correctly waited while the sentence was open).

First real-desktop runs, low thinking, one attempt per case:
- old22 d3: 19/22 answers right on inspection (Office results as read back by the agent), N8 right but never sent done (a reused Calculator frame window, fixed since in the shell's open_app), W1 hit the action limit (right in d2), N6 stopped on a repeated action.
- Hard20 h1: 6/16 scored cases (2, 3, 4, 11, 12, 15); 19 scored 0 hits; 6 failed on an Excel COM "call rejected" while runner and agent both drove the same instance. Private-surface think01 was 5/17; the tool surfaces differ, so this is not a like-for-like comparison.
- Two shell fixes were needed before these runs counted: the test Edge PID (a second launch hands off and exits) and a fresh test Edge per web case (memory growth tripped the engine's 2 GB RAM guard from case 3 on).

## v0.18 · real desktop
Add desktop_bench.py: the archived 22 and Hard20 on the real desktop through the archived shell, with local Qwen4 as its brain. Hard20 sources and boards move from in-process surfaces to loopback pages in the isolated test Edge, and board input is real pointer input. Office tasks run in a fresh visible Excel or Word owned by the runner, which refuses to start when the user's Office is running. Prompts get a harness note (where the task is; leave documents open). Frozen prompts and graders are unchanged. Scores are not comparable with the private-surface runs: the tool surface is the archived shell's (UIA, keys, clicks, the new drag), not the private document tools. 13, 18 and 20 are not run here.

## v0.17
Fix two continuation faults found in hard20v2. A forced answer pass after an inserted observation sent Basalt a grammar start (`_gprompt`) in pre-insert positions, so the engine replayed the inserted turn against the action grammar and failed the request ("tokens already generated do not satisfy the grammar"). The start now moves past every insert; stream_server refuses to start if Basalt renames the key. A failed or timed-out observation upload now rejects that generation only, recorded as `error` on the update, instead of ending the case. Case 13's timeout itself came from host RAM pressure (Basalt warned RAM critical while WSL ran the game; prefill stalled 19.7 s), not from the continuation protocol.

## v0.16
Use Qwen4 message boundaries for continuation-v2 and signal soft stops before vision encoding. Record actual segment cache reuse and reasoning event counts without retaining hidden content. Add revision watching, isolated interactive input, directional counterfactual probes, and prefix and context-limit regression checks.

## v0.21 - MiniSkydive comparison and voice bar (2026-12-21)
- run.py: BASALT_MAX_CONTEXT sets the engine context (default still 16384). MiniSkydive needs 32768; 65536 trips the RAM guard.
- miniskydive_bench.py: old22 and Hard20 case 20 on MiniSkydive, with DeepSeek or the local Qwen4. Every browser open goes to the isolated test Edge.
- Result, single runs. Our shell (w1): 19/22 right. MiniSkydive + Qwen4: 4 wrong (S1, N9, X2, W3), 5 not verifiable (O1, O2, O3, N7, N8). On the 20 tasks the shell finished: 706 s against 535 s. Case 20 on MiniSkydive + Qwen4: 1/0/0/0.
- miniskydive_voice.py: voice session with a floating bar. Speech during a task is sorted by the model (answer, steer, new, stop, ignore) instead of restarting the task. Replies are text only.
- talk_check.py: model-only check of that sorting, 23 of 24 sentences right, about 0.5 s each. 12 sentences were tuned on; the other 12 were unseen at the first retest. The person's own voice test is still open.
- Overturned: "N10 fails because wait_for became shorter". The older run with 10 s waits looped the same way. Cause unknown, needs a live reproduction.

### Voice session, after the first real test (v4, same day)
- Fixed: every request failed after a few minutes, because MiniSkydive still assumed 128K while the engine had 32K. The session config now carries the real size and reserves 6400 tokens for output.
- Changed: the guard no longer minimizes windows or stops tasks. Each click or key asks permit_server first; a protected window makes only that action fail, with the reason.
- Added: a key or mouse button pressed by the person stops the task ("continue" resumes it); pointer actions wait for a still mouse and put the pointer back.
- Speech: language fixed to zh, sentence end after 650 ms instead of 300. Speculative actions on unfinished speech are off. The model is told that words may be misheard.
- talk_check.py: 26 of 28 (four sentences added from the real test).

### Voice session: opens what the user names (user decision, 2026-12-21)
- Changed: the voice session opens exactly the app the user names. It may use the user's own Chrome, Edge, Firefox and Steam. Chat apps, Notion, Claude, Codex and terminals can be opened, but clicks and keys inside them stay blocked. Benchmarks keep the isolated Edge and the full block list.
- The model is told to ask before paying, sending, deleting or changing accounts (an instruction, not a hard block).
- Fixed: the bar's private settings use MINISKYDIVE_SETTINGS_DIR; LOCALAPPDATA was inherited by the apps it started.

### Our own shell by voice (2026-12-21)
- Added shell_voice.py: Qwen4 (32K) + desk-agent with DESK_PERSONAL=1 + SenseVoice ears + text panel. This replaces the MiniSkydive voice session as the route to develop; details are in desk-agent/CHANGELOG.md.

### MiniSkydive voice session on DeepSeek (2026-12-21)
- miniskydive_voice.py takes --brain q4|deepseek (default q4). With deepseek nothing local is loaded, the context keeps MiniSkydive's own 128K, and screenshots go to DeepSeek. Speech recognition stays local.
- Each voice session keeps its history in its own <label>/runs folder, so a new label starts without memory of earlier sessions.

## MiniSkydive: own Esc fixed; three other changes tried and withdrawn (2026-12-21)
- Kept: Esc sent by the agent no longer stops its own task. The server, which watches for Esc, did not know that the bar process had pressed it (`own_esc`). The person's Esc still stops.
- Withdrawn on the user's decision: holding a `say` until the planner checked the screen, limits on repeated keys and clicks, the prompt rule to change only the named part, and accepting `done` without a summary. The two live sessions with them got nothing useful done. Different speech and screens, so the cause is not proven; the check before speaking did add delay (up to 7.7 s for one check).
- From now on: one change at a time, compared before and after on the same sentences, before the user tries it.

## v0.22 · 2026-12-21
- Added the live model session, its MiniSkydive client (`llm.live_session`, off by default), and `--live` for miniskydive_voice.py and miniskydive_bench.py.
- The realtime engine keeps 1 GB of RAM free instead of 2 GB and a smaller checkpoint pool. Livebench b2 and e1 ran short of memory: do not use their timings.
- MiniSkydive: with `agent.proactive_screen_watch = false` nothing wakes the model on a screen change, yet its prompt told it to end ongoing requests at once and wait to be woken. In that setting the prompt now says to go on until the user ends it. With the setting on, the prompt is unchanged.
- Livebench e2 (one run each, before that prompt change): ordinary 4 of 6, live 5 of 6; Moles failed both ways. One run per task does not show a reliable difference.
- Fixed in the live client: the check after a burst of actions has to be JSON. The ordinary request makes the engine enforce that, the live session did not, and one of 12 desktop tasks (live1 H14) stopped on a click written as the check. Such a reply is now asked again through the ordinary request; the session stays open.
- miniskydive_bench.py: when an instruction replaces another, follow the new request. Before, the run ended at the replacement (live1 LChange is void). `--no-wake` uses the voice session's setting for screen changes.
- Live session: checks are held to JSON by the engine's own grammar, and `<tool_call>` is banned in replies (`json` on `act`). Cause: the ordinary client says "effort off" for actions and "low" for checks in the system turn; a session has one system turn and says "low", and the model at times wrote its action as a tool call that was then dropped (live2 H9).
- Desktop repeat after these fixes (live4 against ord4, same tasks and settings): H9 3/3 live, 1/3 ordinary; Moles 2/2 both; H15 1/1 both; H16 0/1 both; H14 0/3 both (tickets taken in the wrong order). Three ordinary runs ended with status "error". No reply in a wrong format in either. Median click to click 839 ms live, 870 ms ordinary: waiting for the screen after an action takes most of a step, so the live session is hardly faster in use.

## v0.23 · 2026-12-21
Corrections to v0.22:
- `<tool_call>` was never banned in the live session: the engine refuses `logit_bias` next to a second slot, and also with a single slot in its default elastic pool (34 refusals in live4). JSON for checks did work.
- live4 against ord4 was not a like-for-like comparison: only the live engine kept images it had seen, and only the ordinary requests changed the prompt opening between actions and checks.
- "Waiting for the screen takes most of a step" is wrong. Of about 0.84 s from click to click, about 0.57 s is waiting for the model's first word and about 0.23 s is settling and capturing.

Changes:
- `service(steady=True)`: ordinary requests with one slot, the image cache, and one prompt opening for actions and checks (steady.py). In a short probe a check re-read 4 of 641 tokens; in eq1 the two checks read 974 and 1,545 new tokens, the new picture included. This is what miniskydive_bench.py and miniskydive_voice.py use without `--live`.
- MiniSkydive, qwen4 dialect: checks are held to a JSON schema with their three fields. With "JSON object" alone the model answered a check with a tool call in JSON.
- MiniSkydive, off by default and on in both entries here: `agent.settle_early` (go on once the screen changed and stands still; the fixed wait is the limit), `agent.short_steps` (later steps do not repeat rules, clock and resolution), `agent.read_ahead` (the screen is read while the user speaks; pictures then stand before the words).
- `--edge` sets the screenshot width in both entries (default stays 1280; the bar gets it too). The token estimate for pictures no longer stops at 1,600.
- miniskydive_voice.py: `--lang en|zh`, English by default. It was fixed to zh.
- miniskydive_bench.py: a run stops for good when the person returns or a protected window comes to the front, and ends only programs and documents it made itself (bench_guard.py). Before, it could go on, and close things it had not opened.
- live_bench.py takes `--arms` with settings, alternates their order, and records first-word times. New task Dense: a full-size table in 14 px text.

Pretend-screen results (three seeds of six changing tasks unless noted):
- eq1, steady against live: right 18/18 both; wrong clicks 8 and 7; median first word 489 and 517 ms; Change turned after 1.8-2.1 s and 2.2-2.6 s. First click about 0.2 s later in steady, because only live read the screen while the user spoke. `read_ahead` now does that in steady too.
- speed1, steady without and with the three speed settings: right 18/18 both; wrong clicks 9 and 4; median click to click, in Change and Popup only, 0.72 and 0.67 s; first click about 1.2 and 1.0 s. They were measured together, not one by one. With 960 px screenshots as well: 0.60 s.
- dense1 and dense2, small text, all three clicks right with none wrong: 960 px 1 of 3, 1280 px 4 of 8, 1600 px 3 of 5, 1920 px 7 of 8. A call takes about 0.27 s longer at 1920 than at 1280.
- Real desktop, 1280 against 1920 px, everything else equal (e1280a, e1280b; e1920a and steady1). Moving target: 2 misses in 4 runs against 24 in 3. Small text without a wrong click: 2 of 4 against 3 of 3. Filter: 22 of 28 hits with 4 wrong clicks against 15 of 21 with 10. Moles 13 of 16 against 10 of 16. First click after about 0.6 s against 0.9 s. So neither size suits both: 1280 stays the default.
- Real desktop, hard boards at 1920 px (steady1, one run each): H9 and H15 right, H14 and H16 wrong, as before. Not run at 1280 with these settings.
- Withdrawn before it was built: small screenshots with an `inspect` command for a large one. The model does not notice that it misreads; it reported the wrong rows as done.
- Known limits of these results, found in a review by Codex (runtime/reviews/codex-v0.23.md) and checked: in all 15 Change runs of eq1 and speed1 one more red button was clicked after the person had said to stop with red, because the old task goes on while the sentence is sorted (skydive_session.py); the score allows one such click. The desktop runs all use the same layout (seed 0).

## v0.24 · 2026-12-22
- MiniSkydive with `talk_while_working`: a running task now clicks nothing from the moment the user speaks until the sentence is sorted. Before, it went on during the sorting (upstream of that, a held action was let go after 6 s even in mid-sentence). An action chosen before the user spoke is dropped if the request changed or it was held for more than 1 s, and the model decides again from a new screenshot. Limit of a hold: 30 s.
- Cost: a question during a task now pauses the task for the sorting, about 0.5 s, and usually one repeated step.
- Task Change: a click on the old target later than 0.3 s after the change now fails the task (one was allowed before). Scores of Change before v0.24 are not comparable.
- hold1 and hold2 (pretend screen, 1280 px, the v0.23 speed settings): Change 6 of 6 with no old target clicked; before, one in each of 15 runs. Turned after 1.5-1.8 s, before 1.8-2.0 s with the same settings. The other five changing tasks 15 of 15; Dense 2 of 3, the known small-text problem. All six changes were sorted as NEW with a real model; an addition to the running task and a question are covered by unit tests only.
- bench_guard.py: never-saved Word and Excel documents are saved to runtime/desktop/miniskydive/left_documents before they are closed; one that cannot be saved stays open and ends the run. Notepad is asked to close and never ended. Tried on a hidden Word and Excel; not yet in a desktop run.

## v0.25 · 2026-12-22 · the work goes on while the user speaks
- Overturned the same day, on the user's word: pausing the task from the first sound (v0.24). A question or remark must not interrupt the work. Upstream paused while the user spoke too; with `talk_while_working` that is gone.
- While the user speaks, the model is asked about the words so far, without a picture, about 0.17 s each: HOLD (stop, no, do it differently) or GO (question, remark, too little to tell). HOLD pauses at once, GO after a HOLD lets the task go on. The finished sentence is sorted as before; the rule that drops outdated actions stays.
- talk_check.py: 30 growing sentences, English and Chinese, 12 of them unseen while tuning. All 14 changes that should hold did, mostly on the second or third word; no question held at its end, 8 of 16 did for a moment on the way.
- The model is told which language to answer in; it had answered English questions in Chinese.
- Pretend screen (ask1, ask2): asked "why this order" in mid-task, it clicked on in 8 of 8 runs, longest gap between clicks 1.07-1.47 s against about 0.71 s with nobody speaking. Change 3 of 3, no old target clicked after the change.
- New tasks Asked and Unasked (numbers one to ten in order, shuffled places). In order in 1 of 5 runs each, with and without the question: speaking is not the cause. Without the three speed settings it was 0 of 5 (ask3), so they are not either: the quick mode, which does not think, loses the order.

## v0.26 · 2026-12-22 · one open stream for speech, screens and actions
- New `flow` operation of live_session.py (live_flow.py): it stays open, takes whatever words and screens arrive, and actions come out. The model is unchanged; only how it is fed.
- live_ears.py: speech becomes words while the person is still talking (CPU, desk-agent's recognizer, about half a second behind the voice). Key `ears` in config/models.yaml.
- What the user said is kept when old turns are dropped (`pinned` on a push). Before, it was lost.
- Context 65536 instead of 32768 for the stream; pictures have their own limit, 28000 tokens, then only the newest dozen or so stay. Measured: at 64K and at 128K alike, reading a picture slowed from 0.33 to 0.7-1.0 s and a click from 0.07 to 0.4-0.9 s somewhere between 50 and 75 pictures. That fits the engine's 256 MiB picture store (about 55 pictures); the cause is inferred, not traced. Re-reading 31K tokens took 2.6 s; with the picture limit a drop costs about 0.45 s.
- Fixed: input read before the stream opened was never answered; a push could wait for the stream that was opening, and then a stop could not get through.
- Clicks are written the way the model was trained to, `{"action": "left_click", "coordinate": [x, y]}`. In our own `click X Y` it gave some heights in pixels on sparse screens: 35 of 42 right, against 42 of 42.
- The screen shows the mouse pointer, so a missed click can be seen.
- live_check.py, pretend screen, synthetic English voice. Acting on unfinished sentences (early3, early4): Moving 2 of 2, Change 5 of 5, Filter 5 of 5, Popup 1 of 5, Asked 0 of 5. Only on finished ones (late3): Moving, Change and Filter 2 of 2 each, Popup 1 of 2, Asked 0 of 2. First click between 2.0 s before and 1.5 s after the end of the speech, against 1.1-1.9 s after it. From a new screen to the click about 0.5 s. Long, 72 s: 40 of 40 with two drops of old screens, 6 needless clicks.
- Open: it repeats a step it has already done when the growing sentence comes in again (Popup: Save twice), and loses the order of numbers (Asked), as every version without thinking has. Not tried on the real desktop or with a real voice.

## v0.27 · 2026-12-22 · the lean shell
- New: live_shell.py (look, listen, act, speak), live_desktop.py (the real computer, `live_desktop.cmd` starts it), live_mouth.py (Kokoro, processor). live_check.py now drives the same shell on the drawn screen.
- live_ears.py uses the recognizer of the older shell (Silero, SenseVoice) instead of the streaming zipformer; key `ears` changed, key `mouth` added.
- Step done twice (v0.26, Popup): two causes, both seen in the logs. The recognizer respells what it already gave and the sentence was sent again; and new words reached the model before the screen its last click had made. Now a respelled sentence is not sent, words within 0.3 s of an action travel with the next screen, what is done is listed, an action that changed nothing is named as such, and the same action chosen on the same screen within 0.6 s is dropped.
- Tried and dropped: sending only the new words of a growing sentence. The model could not put the pieces together (shell2: Popup 0 of 3).
- The model may put `<tool_call>` before its line; that is now read. An answer is given once; after three answers in a row with nothing between them the shell rests.
- Rules of the shell itself: stop (spoken, Esc, the bar's button) ends everything; clicks on a target the model names as send, pay, delete and the like, and Shift+Delete, wait for a spoken yes. This rests on the name the model gives the target. Enter waits for the end of the sentence, and is not asked about.
- Pretend screen, across the last versions (shell3 to shell5, English synthetic voice): Change 7 of 7, Popup 4 of 6 (one of the two failures was the tool tag), Asked 1 of 5 in the right order, Filter 1 of 1, Moles 1 of 1. The versions differed slightly.
- Real desktop: a look-only run, and clicks, typing and keys in a window of our own. No real task and no real voice yet. Free RAM about 2.2 GB while it runs, without the mouth (about 0.5 GB more).

## v0.28 · 2026-12-22 · answers are held to the action format
- First real try by voice: heard correctly, nothing done. It opened with "can you hear me", the model answered in plain words, and from then on it only announced ("I'll open Steam for you") in every later turn. v0.27 had made this worse by reading plain words as `say`; that is taken back.
- The `flow` call takes `schema`, and the engine holds each answer to it (its own grammar support). `think` is now `{"action": "think"}`; the bare word still works without a schema.
- Not shown to be enough: the same phrases on a drawn desktop open Steam, Chrome and Notepad both with the old code and with the new (two runs each). The drawn desktop never reproduced the failure, so it cannot show that this cures it. The real screen differs (3440x1440, many small icons, real voice); which of these set it off is unknown.

## v0.29 · 2026-12-22 · first runs on the real desktop
From here on the shell is tested on the real desktop, typed at through the bar's inbox (runtime/live_desktop/drive.sh). Found there within minutes, none of it visible on the drawn screen:
- The first action ended the shell: the log line had two `at` fields. The log's time is now `t`.
- After opening Steam and Chrome the engine answered nothing: it had filled free memory (about 16 GB, 7.4 needed) and stops below 1 GB free. `resident-budget-gib` 8 for the live and steady services, `BASALT_RAM_GIB` to change it. 22 real screens each: median 693 ms against 680, all clicks right; free memory at the end 6.3 GB against 1.9.
- Every step was done twice: a screen from before the action was already waiting and got answered. Now no screen goes in while an answer is owed or within 0.12 s of an action; finished sentences still go in at once. The same app is not started twice within 5 s. This also means screens no longer arrive while the model thinks.
- A model silent for 6 s is reported in the bar. An action that hangs for 10 s writes hung.txt: one click hung in real3, cause unknown, not seen again.
- Real desktop, one run each: calculator 12 x 7 in about 3 s, a Chrome search in about 4 s, no repeated step. Pretend screen by voice: Change, Popup, Moles, Asked 1 of 1 each.
- Browser Back missed 14 times (it hit Reload): the screen is 3440 wide and shown at 1600. Ten tiny buttons: 8 right at 1600 and 2048, 9 at 2560, 10 at 3440; a new screen takes 0.64, 0.91, 1.12 and 1.99 s. So 1600 stays, and after three clicks in a row on one spot the model is told and gets one screen at 2560.
- Not solved: in real6 Back was missed three times again, with a scroll or an answer between the clicks, so the note above never came. Switching to the calculator in the middle of that worked at once (25 + 17, 3.1 s).

## v0.30 · 2026-12-22
- Ears: SenseVoice, which hears whole sentences, is replaced by Confucius4-R2T2 (1.7B, Q4_K_M) with the model's own streaming rule over llama-server. Why: a sentence was cut after 0.5 s of silence and each piece heard on its own, partial results left out the quiet parts, and names were misheard. On 12 made-up sentences at speaking pace the old ears lost the start of one, cut all 3 with a 0.7 s pause in pieces and missed 雀魂 twice; the new ones did none of that. Not measured on a real voice yet (record_me.py makes the recordings).
- A sentence ends after 1.0 s of silence instead of 0.5 s. Half a sentence is passed on from 3 words on. Typing, Enter, saving and closing wait for the end of the sentence.
- Spoken answers are off; `--aloud` turns them on (`--quiet` is gone). `--keep` saves what was heard. `--no-card` runs the recognizer without graphics memory.
- Repeated talk ends even with waits in between. What makes no sense is waited out without a word.
- Tried and dropped: names of installed apps and open windows as a hint (nothing better, punctuation lost); an end-of-turn model (LiveKit's may only be used inside LiveKit, the open ones are close to plain silence for Chinese on LiveKit's own list).
- Memory: recognizer all on the card 3.5 GB, 0.07 s a step; listening on the processor and writing on the card 1.5 GB, 0.11-0.16 s (default); none 0 GB, 0.33-0.39 s. The server used to outlive its parent and hold 1.5 GB, which doubled the model's answer time; it is now tied to it.

## v0.31 · 2026-12-23
- live_desktop.py `--screens asked|always` (default asked). `always`: every new screen of the open stream is answered when no answer is owed. `asked`: one answer for each screen the shell asks about.
- Tried and removed: `marked` (screens carried a mark that said whether to answer). 18 small tasks each, 2026-12-22: asked 11, always 10, marked 7 right. Moving-square game, one minute: asked 61 hits, always 62 (15 answers repeated an old screen), marked 67. More screens did not make clicks faster: 0.6 to 0.7 s of each click is reading one picture and writing one answer.
- Not built, on purpose: clicking before the answer is complete, sending only the changed part of a screen. Both would have patched the speed of one game.
- Hard evaluation (night/hard): 50 tasks, four rounds. The games are local web pages; a random player fails them, a competent one passes most.
- Hard evaluation, during the first night: a test attempt overwrote `工作簿1.xlsx` in the user's OneDrive documents, a file that an earlier attempt had most likely made. Macros and saving new Office files are refused since. r_cart is now held against the shop's own product list; numbers beside Chinese text are read.

## v0.32 · 2026-12-23
- Two more ways of deciding, on trial, not the default: `now` (no past, but the state of things) and `think` (a little thinking before each step). Why: ten stuck moments of r2, asked again offline three times each. With the full past the old action came back in 27 of 30; without past actions, or with thinking, far less often. Fewer repeats were not yet more right steps, so both run the real tasks.
- Seen there: every past answer is written with an empty thought, and with thinking switched on after such a past 13 of 30 answers came without any.
- Dropped before building: several actions from one look. Nobody can tell that a step went wrong when every step reports success (w_contract: 326 steps, no error, a ruined text).
- Unattended runs: Alt+S, Alt+O and Space on the button are refused too in file boxes outside the task's folder. Tried on a new Excel and Word file with Ctrl+S, F12, Enter, a click on Save and Alt+S.

## v0.33 · 2026-12-23
- Removed: "spoke three times = done" (logged as `waits` now), "Already done" and the instruction to trust it, the verdict and advice after three clicks on one spot (the count and the sharper screen stay). An `empty area` or `empty line` is no danger any more; emptying something still is asked first.
- Changed: actions are reported as sent, with what was there, instead of carried out. Why: in w_contract a click meant for one button hit another, and nothing told the model.
- Changed: open_app brings an open window forward instead of starting the app again.
- Found by the review of the first draft and fixed: a picture alone counted as a change; the record of one action could be told with the screen of another; a window titled "Word" of any program counted as Word.
- hard_run: ctrl+shift+esc is refused; leftovers of the VS Code test profile are removed before each task that uses it.
- First comparison, ten original tasks on the real desktop, once each, `quick`, seed 2 (r8_old, r8_new): whole tasks right 0 and 1 (k_signups), checks passed 3 and 13 of 46, nine of the ten more from two tasks (w_minutes, k_signups). Out of time 7 and 6. One run each proves little; repeating the same action is not solved.

## Tried and withdrawn: the model without its own earlier actions · 2026-12-23
- Tried as `seen`: requests, screens and measured changes stayed in the conversation; the model's own clicks and keys were dropped after each decision, only the last one was told. Temperature 0 as before. Why: whole sequences of actions recurred in r8_new, and copying its own past was the suspected cause.
- Six original tasks, once each, seed 2 (r8_new -> r9_seen): k_signups 5/5 -> 0/5, w_minutes 4/5 -> 0/5, w_contract 1/4 -> 1/4, c_rename 0/5 -> 0/5, c_tests 0/4 -> 0/4, p_repair 1/4 -> 1/4. Checks 11 -> 2 of 27.
- In the four tasks that loop, actions already done within the last six fell from 891 of 944 to 96 of 299. That fits the suspicion that the past feeds the loops but does not prove it, as runs also ended earlier; without its past the model did not get further. In k_signups it pressed ctrl+s 14 times in a row all the same, on a sheet filled into the wrong cells.
- Flaw of the trial: what the model said stayed in the conversation. In w_contract and c_rename it then repeated sentences instead of actions until the run ended; c_tests also ended with sentences, but different ones. The two tasks that got worse did not end that way.
- Withdrawn under the rule set beforehand (fewer repeats without more right = dropped). The code is as in v0.33; the trial's code is in runtime/hard/r9_seen_code.

## Tried, not adopted: Muse Glimmer 1.5 30B; two small test scripts · 2026-12-23
- Muse ran on Basalt 0.11.0 with the community pack STQ 3.00bpw, ordinary requests only. The model file and the code that started it were removed the same day at the user's request; the results stay in runtime/hard/pace_muse.
- night/hard/pace.py, limit set beforehand 1.5 s a step: Muse at its lowest thinking level 3.05 s on single screens and 2.16 s in a growing conversation, Qwen4 0.73 and 0.57 s (medians). So no change to the live session, no desktop run, no picture test. Whether it loops less was not measured.
- Also seen: 3 of 18 answers broke the JSON form in spite of the schema; a context of 32768 does not fit beside the desktop, 16384 does.
- night/hard/see.py: ten stored screens, Qwen4 asked what is wrong and whether the work is finished. Right 10, 9 and 10 of 10 (whole, enlarged, thinking), but nine of the ten were unfinished, so always answering "no" scores 9. The Crop button was found 0 of 3 times.
- All that was tried, with the mistakes made in testing: 踩坑记录.md.

## Measured, nothing changed yet: what programs can read of a window · 2026-12-23
- night/hard/facts_probe.py opens the ten original tasks without a model and reads focus, selection and visible content through UI Automation. Word, Excel, local pages and, with `editor.accessibilitySupport` on, VS Code give their text in 1 to 126 ms once the control that holds it is known (0.02 to 0.7 s the first time). A GitHub page takes 0.7 s, PowerPoint gives no slide content, Paint only its size.
- Measured in full: three of the ten tasks. Three more rest on one extra try in VS Code, two can be read in part, two hardly. The limit set beforehand (most tasks, under 0.2 s a step) is not shown to be met.

## Tried on old records, not adopted: the exact state in place of the report · 2026-12-23
- night/hard/next_step.py rebuilds 18 moments of old runs and asks for the next action, once after the old report and once after a hand-checked state (selection, active cell, what the last action changed). Twelve moments before a mistake: 21 of 48 answers good with the old report, 23 of 48 with the state; at temperature 0, 5 of 12 both ways. Told that another word is selected, the model still types over it.
- So the desktop trial was not run and the shell stays as it is. Not a proof for whole tasks: only the last report was replaced, and what counted as good was too lenient (踩坑记录.md, section 十二).

## Tried on old records, not adopted: history without the model's own words for its clicks · 2026-12-23
- night/hard/no_target.py: 24 moments right after a click, the same true state both ways, the target words kept or removed. Of 12 wrong hits 0 were saved either way at temperature 0 (limit set beforehand: 4 more); of 12 right hits 12 went on well with the words and 11 without. The shell stays as it is.
- Missing small targets is common (13 of 29 clicks on named Excel cells, without one task that missed 68 in a row) but starts only two or three of the nine failed tasks of r8_new.

## Changed: an answer may be 2000 tokens long, was 400 · 2026-12-23
- A long text to type was cut in the middle, refused as "not understood" and written again: 182 times in two tasks of runtime/hard/res1080, 12 times in earlier runs. `turn` events in the log now carry `written`, the tokens of the answer. Not yet tried on the real desktop.

## Tried, not adopted: the screen at 1920x1080 · 2026-12-23
- night/hard/at_1080.py, the ten original tasks: 1 right as before (another one), limit 3. The screen size is put back by the script. Sending only the front window was not built: in 9 of 10 sampled screens it fills the screen already.
- night/hard/target_first.py (target named before the coordinate): stopped after 2 of 4 tasks, both wrong; undecided.

## Measured, nothing changed: Gemini Helium at the same old moments · 2026-12-23
- night/hard/cloud_step.py and cloud_pace.py. Wrong hits saved 7 of 12 (Qwen4 0), right ones carried on 12 of 12 (12), sensible step before a mistake 11 of 12 (5), at minimal thinking. Median 3.3 s a step with one screen, 4.9 s with eight, against 0.4 to 0.8 s locally. Whole tasks were not tried.

## Added, not yet run on the desktop: whole tasks with a cloud model · 2026-12-23
- night/hard/cloud_run.py: hard_run with Gemini behind the unchanged shell. Sent are all the words and only the newest screen; "think" is not offered. Bounds: 60 actions or 5 minutes a task, 5 dollars a label. Tried on one drawn screen only.
- Sending only the front window is open again (was: not built). The windows fill the screen but are mostly empty: in eight of ten tasks at most 18% of the columns of the work area hold anything.

## Tried, not adopted: whole tasks with cloud models; target first · 2026-12-24
- cloud_run.py, Gemini Helium: 1 of 5 (limit 3), median 4.24 s a step. target_first.py: 0 of 4 (limit 2). The shell stays as it is.
- Added night/hard/sky_run.py and sky_serve.py: hard_run with MiniSkydive and DeepSeek V4.1 Flash. 1 of 5, then 0 of 5 with two faults of the trial corrected. MiniSkydive types only the first line of a text over several lines and stops when a check is not valid JSON, so this does not judge the model (踩坑记录.md, section 十六).

## Removed: the reminder about clicks on the same spot; tried, not connected: read and write for tables · 2026-12-24
- The shell no longer counts clicks on one spot, says so or sends a sharper screen after three of them (`SAME_SPOT`, `AGAIN`, `repeats`, `Desktop.closer`). It had not stopped the loops.
- New actions `read` (sheet, range) and `write` (sheet, cell, rows), offered only by a world with `tables = True`. No desktop world has it, so nothing changes in ordinary use. There the model may think up to 3000 tokens when it asks to, elsewhere 300 as before.
- night/hard/table_run.py, ten frozen tasks on a workbook in memory, once each: 3 right, 4 with an unclear sheet name forgiven, 5 at the very most; limit 7. So it is not connected to Excel and not developed further (踩坑记录.md, section 十九). The code stays, so that the trial can be repeated.

## Tried: the newest MiniSkydive with its shell on · 2026-12-24
- Added night/hard/sky_new.py and sky_new_serve.py (upstream 71742ef, unchanged, in ../miniskydive-latest) and ds_think.py. Ten original tasks at 1920x1080 with DeepSeek V4.1 Flash: 6 right by the checks, 7 by the files (one check lost its workbook). All seven were done through the shell or the Office interfaces, not by pointing. The other three stopped when a check was not valid JSON (踩坑记录.md, section 二十). Our own shell is unchanged.
- hard_run.py: Enter on the OK, Yes or No button of an Office message box is no longer refused as saving a file.

## Added: the newest MiniSkydive with our own ears · 2026-12-24
- sky_app.sh starts it (✕ on its bar ends everything), sky_ears.py puts Confucius4-R2T2 and our rules for the start, pause and end of a sentence in place of SenseVoice and its 0.3 s cut. MiniSkydive's source is unchanged; settings and logs are in runtime/sky_app. On 8 made-up Chinese sentences with pauses (night/sky_ears_check.py) its own ears cut 6 into pieces, ours none; both misheard one opening. A finished sentence takes about 0.7 s longer to be passed on.

## Cleanup: old experiments removed, the test Edge signed in to nobody · 2026-12-24
- Removed what none of the three ways in (live_desktop, sky_app, the hard evaluation) uses: the private Qt and Win32 surfaces, Hard20 in memory, the streaming experiments v0.11 to v0.16, Luanti, mahjong, the first night run, live_bench, shell_voice, and the finished one-off trials beside the hard evaluation, with the tests that covered only them. All of it is in git under the tag before-cleanup-2026-12-24. ARCHITECTURE.md now describes only what is left.
- run.py only starts and stops a model; its old command line is gone, `service` is unchanged. Starting a model no longer loads PyQt5, nor sets QT_QPA_PLATFORM=offscreen for everything started afterwards. The Hard20 prompts (`GOALS`) moved from baseline.py to hard_data.py.
- The test Edge was not isolated: its profile was signed in to the user's account and had the user's extensions, a bank's among them. It was replaced, and hard_run.py calls test_browser.prepare() before every start (see ../desk-agent/CHANGELOG.md). Results on web tasks before this date were made with the signed-in profile.
- Records: of r1 and r2 the pictures and saved pages are gone, steps, results and checks stay. The rounds void, smoke, smoke3 and sky_new_try are gone.
- Checked: all four test suites (ARCHITECTURE.md, Tests), prove_web.py, prove.py for four Office tasks, and one real start of the local model with an answer. Not run since: a live voice session, a real hard_run or sky_new task, the desktop benches, prove.py for the other tasks.
- 踩坑记录.md: what went wrong during the cleanup, and the lessons from the deleted Opensky notes.

## Added: the newest MiniSkydive with the local Qwen4 · 2026-12-24
- sky_new.py takes q4 as a third argument: one local engine for the whole run, ../mini in place of the original, no cloud. Without it nothing changes (DeepSeek, the original).
- ../mini, branch traidy: the check step is asked for as a JSON schema with three required fields when the model is Qwen4, and pictures are counted at their real size in tokens. Two of our four new tests cover the first, two the second and what stays as it was.
- Result on the ten tasks, once each: 10 of 10 by the grader. Two serious faults came with it: three slides lost and rebuilt without a word to the user, and 70 tabs opened in the user's own Edge. Neither is fixed. 踩坑记录.md, section 23.

## v0.34 our MiniSkydive: commands first, originals, log, voice that adds · 2026-12-24
Every change to ../mini is a patch of its own in ../desk/mini-patches. ARCHITECTURE.md, v0.34, says how it works now.
- Behaviour: work on files goes to commands at once, not to clicks. This overturns upstream's prompt, which clicks whatever is visible. With the right screen in the picture that prompt made w_contract fail (254 s, 78 clicks, Word closed without saving); while the wrong screen was photographed it had been done by command only because the document could not be seen.
- Format: the check has a fourth field, `command`. Only that is run, so no explanation can end up behind a command. `say "..."` there is told to the user.
- Behaviour: files are copied before a command can change them; the user is told at the end what was changed, deleted or made. Ending programs by force, opening browsers and fetching windows by command are refused.
- Behaviour: a sentence said during a task joins it; it no longer replaces the task. "停" stops it as soon as the word is heard; when the sentence goes on, the task is taken up again with it. "停" with nothing running does nothing (before, it became a task). Watching the screen without being asked, and acting on half a sentence, are off.
- Behaviour: closing an Office document without saving is refused too. Moved files are told as moved; before, sorting thirty files was told as "Deleted: … New: …".
- Fixed: one hanging connection to the local engine ended the whole task (r_cart, 100 s in). It is tried again now.
- Fixed: windows on the user's other screen were invisible to the model and it did not know. It started Calculator three times (m_steps) and read a picture as printed letters (f_paint). It is told now, and new windows come to the main screen.
- Fixed: when the user spoke, the click that was waiting was dropped, but the next message said both "not done" and "landed here"; digits were left out on the calculator.
- Fixed: two sentences while a finished task still told its result became two tasks at once, and only the second could be stopped.
- Fixed: a command was refused as "system power command" when any text in it held "reboot", "shutdown" or "halt". The title "requires a pc reboot" was refused twice, and the model wrote "restart" into the user's table instead. Only what really switches the computer off is refused now, and PowerShell's `Restart-Computer`/`Stop-Computer`, which passed before, too.
- Fixed: a question could end without an answer. The check wrote "86 folders, to be told with say" into its plan and ended the task, and nobody said it (2 of 8 sentences in one voice check). If nothing was told since the user spoke or a command last ran, the text of the last check is told; the check is also told that nothing is said after it.
- Fixed: `\t` and `\n` inside a Windows path were read as tab and new line: "...\work\traidy-live" was told with a tab, and `type "C:\new..."` would have pressed Enter (types.unescape).
- Fixed: closing the small sheet behind a PowerPoint chart was refused as "loses what is not saved".
- Fixed: `say "..."`, copied from the instructions, was told to the user as the answer.
- Changed: more ways to say stop ("好了好了，停", "行了别弄了"), and "你停个" / "停额", which the recognizer makes of a lone "停".
- Changed: if the user says a document is open, the result goes into that one, not into a new file (r_issues).
- Fixed (grader): f_paint also wanted the word "Phone" black, not only the number.
- Changed: after a command that brought up a window, the check gets a picture. Before, it was told "on the screen now" and saw nothing, so it printed a picture as letters to read it (f_paint).
- Fixed: `open_app` with a name nothing has put up a dialog of Windows and waited for a click, 45 s, until the task was given up. It fails at once now.
- Fixed: `start mspaint a.png` was waited for until the 30 s were over, and Paint was then ended.
- Fixed: `cmd /c "… """` lost only half of its quotes. Windows' own commands come before those of Git (`find` searched the whole disk).
- Changed: a lone "停" was heard right by 3 of 8 made-up voices; told of the short words, the recognizer gets 7 of 8, all stop words 62 of 64 (before: 53).
- Format: `journal.jsonl` in every session folder holds every step.
- Fixed: the picture showed the side screen when Windows listed it first. **This was the reason for the "window hunting" in the first ten tasks, not the model.** The original still has it.
- Fixed: `python - <<'EOF'` works on Windows. A stopped command is ended together with what it started.
- Tests of the hard set: a result was answered with "Nobody else can answer…" as if it were a question (5 times in 3 tasks); the fence took the `e:` in `except X as e:` for a drive. Both corrected, so results before and after are not strictly the same test.
- Added: mini_voice.cmd (mini_voice.py, mini_serve.py), the voice session with the local Qwen4. Clicks, keys and commands are kept away from private programs, passwords, accounts and disks; whole folders are only deleted into the recycle bin.

## v0.35 · the user's words and its answers side by side
- Changed: words and answers shared one caption, so an answer covered what the user had said. Now two columns above the bar, left the user, right the agent with its steps and state; nothing said disappears.
- Format: new message `agent.doing` {what, text} from the server to the window (in journal.jsonl as `window.agent.doing`).
- Measured, not changed: where the time goes (ARCHITECTURE.md, v0.34). A step takes 0.59 s with nothing new to see and 2.96 s with a new picture.
- Known and left: a Chinese sentence can appear in English while it is being spoken (4 of 74); the whole sentence was Chinese each time. The recognizer guesses the language from very short sound and keeps to it until a pause. Five ways of handling it were compared on made-up voices; none of them failed there, so it does not show which is best.
- Fixed: it answered in Chinese although the user spoke English throughout. Nothing told it the language, and at every start it reads its last talks, which were Chinese. Now the program names the language of the last words next to them (mini: said.py `answer_in`). Wrong language on the local model, 16 sentences: before 9, a rule in the system prompt 7, a general rule next to the words 1, the language named there 0.
- Third voice session, English, 29 clicks: two went to the wrong window (it aimed at a button of Antigravity while Chrome lay in front), "Connect" was pressed twice.
- Corrected: the "1.5 s from the last word to the first reaction" told before was counted from the end the program declares, 1 s after the last word. It is about 2.6 s.

## v0.36 · one shell, five models, a switch
- Added: the model is chosen with a button on the bar, at any time, or with `mini_voice.cmd --brain NAME`: Qwen4, Qwen4 with an open conversation, DeepSeek, Gemini Helium, Gemini 3.5 Flash-Lite. What they want differently is in one table (mini: llm/dialects.py); the shell is the same.
- Added: Qwen4 with a conversation that stays open in the engine is connected to the present shell (before: only to the old copy). It reads the screen while the user is speaking.
- Changed: a sentence said while an answer is being written goes into that answer, with every model. Before, it waited for the next question, and the answer was thrown away afterwards.
- Changed: a check in the wrong form is asked for once more. DeepSeek sometimes wrote a tool call of its own instead; that ended 3 of 10 tasks in an earlier trial.
- Boundary: choosing a cloud model empties the conversation, hides everything recorded before, and tells it no path with the user's name. Keys stay in the server's memory.
- Fixed: the local server took orders from any website open in a browser (its port is random, so it had to be found first). Requests from other pages are refused now.
- Format: `POST /v1/brains`, messages `session.brains` and `brain.used`; in journal.jsonl `input.added` has `at_once`.
- Measured: table in ARCHITECTURE.md (v0.36). The open conversation saves 1.1 s at the start of a task, nothing inside one.

## v0.37 · one repository
- Changed: desk-next, desk-agent, mini and the borrowed parts of two more MiniSkydive folders are one repository now. The program is `voice` and `mini`, started with `start.cmd`. Behaviour is the same.
- Changed: MiniSkydive's Python moved to mini/.venv, the Python of the model's commands to voice/.venv (without the OCR packages that the model had installed during a test). Records are in voice/runtime and eval/runtime.
- Changed: the hard evaluation is a folder of its own, `eval`, and needs only voice and mini. sky_new.py is evaluate.py now, sky_new_serve.py fenced_server.py, hard_run.py attempt.py with desk.py, sky_run.py sky.py. Tasks and checks are the same.
- Changed in the evaluation: the mouse and keys are always those of the MiniSkydive that is tested (before, programs were opened by the version of 12-19); the bar is not shown; "浏览器" and an address given as a program no longer reach the user's own browser; the local server gives out only the games, not the checks.
- Removed: the earlier shells (live_shell, live_desktop, the desk-agent prototype, MiniSkydive of 12-19) and with them spoken runs, comparisons with the old shell and the older test sets (old22, Hard20 as a set, live tasks). They are in the full histories in the backup folder.
- Not tried since: a whole evaluation run on the real desktop. Tried: all tests, the whole chain with a stand-in model and hands that only take notes, the checks of six tasks.
- Removed: sky_app.sh (choose DeepSeek on the bar instead), publish.sh (the folder is the published repository itself), and what nothing calls any more: loop.sh, live_agent.py, holo_stream.py, ocr_server.py and others of desk-agent; Android, the arena and the pictures of mini.
- Paths in older entries are those of their time.

## v0.38 · Gemini Live operates, Gemini Flash thinks
- Added: the model `gemini-live`. One model hears, sees and acts over an open line, another (gemini-3.8-flash, later gemini-4-helium) is asked when something has to be worked out. The way of working is that of Qura, which exists only for the Mac; hands, boundaries, bar and log are ours. Structure: ARCHITECTURE.md, "A model that operates by itself".
- Added: windows are read as text (UI Automation), and controls are found by their names. Before, everything but commands went by places in the picture. Only this model uses it so far.
- Added: sending, deleting and buying wait for the user's word (this model only). Qura has dropped that.
- Added: the user's own click or key stops this model at once.
- Changed boundary: with this model the sound goes to Google as well, and sound and picture go all the time it is on, not only with a question. "Sound stays on this computer" holds for the other models only.
- Format: `POST /v1/brains` takes `thinker`; `session.brains` and `brain.used` have `hears`, and `thinker` if there is one; `agent.doing` has `what: step`; new kinds in journal.jsonl (`live.*`, `operator.*`); `[prices.*]` in config.toml may have `audio_in`, `image_in`, `audio_out`.
- Changed: comtypes moved from eval/vendor to voice/vendor, because the program itself needs it now.
- Different from Qura: the second model finds what has no name; the mouse does not glide; commands can be run; typed words go with the text of the window.
- The default stays Qwen4 until this has been run for real.
- Tried: once for real by the user, two minutes in the menu of Dota 2. It hears, answers, clicks and stops at the user's mouse; it misses small labels and says "done" when it is not. Numbers in ARCHITECTURE.md.
- Changed after that run: the service remembers 16000 tokens at most (it was billed for 70000 with each step); what the model still says after the summary of a task is no longer shown.
- A second real run (four minutes, screen at 1920x1080) missed the same labels and faces: a smaller screen was not the answer, though a drawn menu had said so.
- Changed after that: what has no name in the window's text is looked for by gemini-3.8-flash in a picture 1920 wide (was: by the live model itself, 1280 wide); after a click the picture has a red cross where it landed; "completed" is held against the picture when only the picture can prove it; pictures are kept (`frames/`: found, clicked, checked); when Google's spending cap is reached the user is told and nothing is tried again. With real services on pictures of real pages: 19 of 20 hit, none wrong, about 4 s for a click (was 0.7 s).
- Decided: this line uses Gemini models only.
- Changed: the second model is gemini-4-helium instead of gemini-3.8-flash, at the user's wish the quicker one of Helium and Hydrogen (3.8 and 4.0 s, 8 of 8 each).
- Format: `desktop_act` has no `x`, `y`, `x2`, `y2` any more while there is a `thinker`; new kinds `operator.find` and `operator.check`; `model.call` has `call` `find` and `check`.
- A third real run (3.5 minutes, Dota 2): everything it clicked was the right thing, but it was slow, and Google's spending cap ended it. Numbers in ARCHITECTURE.md.
- Changed after that, for speed: keys that follow each other wait 0.06 s instead of 0.75 s where there is no text to watch, and a last key only until the picture changes; "completed" is no longer checked when nothing was looked for in the picture; a place that was found is remembered while the picture around it stays the same. Not run for real yet.
- Format: `operator.find` has `remembered`. After a key that another key follows, the result is `visual` and does not say whether the key had an effect.
- Open: 0.75 s of waiting after a click where there is no text to watch; a first search takes 3 to 6 s; it may click although told only to look; it sometimes only talks instead of beginning; any touch of the mouse ends the task, which is too strict in a game.
- Not tried: windows with readable text, for which this way of working is made; typed words; asking before sending, deleting and buying.
- Not known: the prices of gemini-3.8-flash and gemini-4-helium (the cost is logged as unknown).

## v0.39 · Holo finds the words
- Added: four more models to choose, `deepseek+holo`, `helium+holo`, `live+holo`, `live+holo+helium`: the same cloud models, with the small local Holo-3.1-4B finding places by the words that stand on them. Started with one of them, the bar offers all cloud models with it and without. Made so that the user could compare them. Structure: ARCHITECTURE.md, "A small local model that finds words".
- Decided: Holo never moves a click to a place where the words have not been read again. It takes similar words for each other, and it never says that something is not there.
- Overturned: "it hits nearly everything that has words". That was measured on English pages. Of small Chinese words it finds between half and nine tenths, by the kind of page (ARCHITECTURE.md).
- Fixed: when the user spoke while keys were still to be pressed, these were left out as intended, but the rest of the same answer was carried out, so "Combo cast on the dummy" was said although nothing had been pressed (DeepSeek, Dota 2, 2026-12-25). Now the rest is left out, too, and the next step comes at once instead of after a check.
- Changed: started with a cloud model, the program no longer loads Qwen4 (it takes the whole graphics card); the bar then offers cloud models only.
- Format: an action may be `click X Y "words"` (also double_click, right_click); `POST /v1/brains` takes `pointer`; `desktop_act` has `words`, and `x`, `y` again with live+holo; new kinds `pointer.place`, `pointer.none`; `operator.find` has `words` and `by`.
- Tried with the real services on drawn and public pages only, no click carried out on this computer: all four work; with live+holo+helium a thing with words is clicked 1.0 to 2.1 s after the words (about 4 s before). Not run for real.
- Not what the user had in mind with DeepSeek + Holo: DeepSeek is still asked at every step, so it gets no quicker. See the end of that section in ARCHITECTURE.md.
- Decided by the user on 2026-12-25: models are not joined. One model does a whole task, as before, by default Qwen4. What v0.38 and v0.39 added stays in the program and is used only when it is chosen. What was tried, and what was only read about: 踩坑记录.md, section 26.

## v0.40 · qura: a folder of its own
- Moved, at the user's wish: the way of working after Qura (v0.38) lay in four folders of mini. All of it is in `qura` now, beside `mini`: 13 files from mini/src/skydive_agent, no_ears.py from voice, its tests, and Qura's licence. How it works has not changed; in the moved files only the imports are different.
- Changed: mini no longer knows it. A session looks up the dialect of its model in `skydive_session.OPERATORS`; voice/mini_serve.py plugs qura in (`qura/plug.py`, which also has what stood in the session for it). mini runs without qura, as in the evaluation.
- Changed: a model that operates by itself is refused (`POST /v1/brains`, 400) where nothing is plugged in for it. The model before stays in use.
- Tried: the real server with a made-up Gemini Live on this computer: one typed sentence, one command, the task closed as it should. Not run for real.

## Measured, nothing changed in the program: is the thing to click in a list made without a model? · 2026-12-25
- The user's idea: circle everything on the screen, then let a small decision model pick. `eval/candidates.py` tests the first half only: OmniParser V2's detector (`omniparser-v2-icon-detect-v3` in the registry, MIT) and the text recognition of Windows, on 12 saved screens with 161 targets marked by eye beforehand. Line set beforehand: 90 %.
- 155 of 161 = 96 % are in the list (detector alone 94 %, text alone 45 %); windows and web 99 %, Dota 2 93 %. Above the line.
- But only about 65 of the 161 have a name that can be used; of the 75 found targets without words none has. A model that only reads cannot pick the others. A list has 227 places (median), in 5 of 12 screens more than the 255 that Jev takes; cut there, one more target is lost. Details and limits in 踩坑记录 section 27.

## v0.41 · three ideas from FlashCUA, measured, none switched on; three errors fixed · 2026-12-29
- Added, switched off (`repeat_hold_ms = 0`; 4000 switches it on): when the model wants to do the same action again and the screen has not answered the first one, it waits until 4 s after the first. If the screen changes meanwhile, the second is left out and the model sees the new screen (mini: agent/repeats.py). On 2026-12-24 Connect, the choice of the account and Continue had each been clicked twice. Structure: ARCHITECTURE.md, v0.34.
- Measured with Qwen4 on a drawn shop page whose cart shows a click at once, after 1.6 or after 3 s (voice/check/slow_page.py, 3 runs of each case). Slow page: too many clicks in 15 of 18 runs before, in 1 of 18 now (there the check had it click about 100 pixels beside, which does not count as the same place). Quick page, one click wanted: right 6 of 6 both ways, 1.6 s each. Price: on a quick page the second click that is really wanted comes later, 5.8 s instead of 2.1 for the task, once in a row of them. The line set beforehand said that quick pages must not take longer in all; they took 29.1 s instead of 17.4, so it stays off. Not tried by voice on real pages.
- Format: `action.result` may have `error` "not repeated: …" and "left out: …".
- Fixed: an action that was not carried out counted as a repetition, so that two of them brought the slow check.
- Fixed (upstream): cutting the history with nothing left to drop deleted its summary.
- Fixed: when a task was stopped, actions that had been left out because the user had said something more stood in the history as done.
- Added, switched off: old pictures become small when the history is cut (`old_picture_edge`, `full_pictures`). Below the lines set beforehand.
- Not adopted: Basalt 0.11.0, and a larger spare of video memory. Numbers: ARCHITECTURE.md, "Where the time goes"; 踩坑记录 section 28.
- Overturned: "a new picture takes longer the more pictures the conversation holds". Other programs on the computer were the reason.
- Added for measuring: voice/check/replay.py (plays a recorded session again), take_vram.py (a program that takes video memory), slow_page.py (a page that answers late).
