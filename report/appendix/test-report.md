# Full test report (Windows 11, tested by hand)

Seven tasks, each ending with "close without saving":

- **T1:** three lines in Notepad.
- **T2:** 128 × 37 in Calculator, then type the result into Notepad.
- **T3:** a title and two lines in Word, title in bold.
- **T4:** three rows of data in Excel and a sum.
- **T5:** a new folder in Documents in File Explorer, then rename it.
- **T6:** read out the main display's scale.
- **T7:** write 1 to 10 in Notepad, changing the instruction halfway to "stop at 5 and add a line saying done".

## 1. Recorded round: Gemini Live, each task once typed and once spoken (2026-12-19)

Results are judged from **the final screen in the recording**, not from the model saying it was done.

| Task                    | Typed                                                                                                                                                         | Spoken                                                                                                  |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| T1 Notepad              | **Pass** (twice, 16–18 s)                                                                                                                                     | Fail: line breaks lost, the three lines ran together, retyped 4 times until the tester pressed Esc      |
| T2 Calculator → Notepad | Partial: Calculator gave 4736, but a "no visible effect" pause, then after Carry on 4736 was typed twice, after leftover text in Notepad                      | Fail: Notepad shows garbage "1w3824", yet the model reported "13,824 typed into Notepad"                |
| T3 Word                 | Partial: all three lines correct; the bold selection was off (covered "Weekly Plan" and "Mon" from the next line); 4 "target changed" pauses, 15 rounds, 49 s | Not run (no spoken attempt in the recording or the log)                                                 |
| T4 Excel                | Fail: headers and data in the wrong cells, no sum in B5, yet the model reported done                                                                          | Fail: messier ("price" written 3 times, formula in the wrong place), model reported done                |
| T5 File Explorer        | Fail: 20 rounds, 54 s, then a "target changed" pause right after the tester pressed Allow                                                                     | Fail: "target changed" pause after two Allows                                                           |
| T6 Display scale        | **Pass:** read 100% (13 s)                                                                                                                                    | **Pass:** read the scale                                                                                |
| T7 Change of mind       | Fail: line breaks lost, "1 to 10" became "12345678910", the model cleared and retyped for 18 rounds, then the tester pressed Esc                              | Fail: screen shows "12345done" (line breaks lost), yet the model reported "stopped at 5 and added done" |
| **Total**               | **2 pass, 2 partial, 3 fail**                                                                                                                                 | **1 pass, 5 fail, 1 not run**                                                                           |

- Gemini cost for the round: **$3.19** (screenshots pile up in the context, so later steps cost more).
- The model took about 1 to 1.5 s per step; a task took 12 to 54 s.
- Video 0:00 is 21:05:02 UTC in the log. The first typed T1 ran before the recording started.

## 2. Problems this round exposed

| Problem                                                                                                                         | Tasks affected                                                                 | Evidence                                                                        | Status                                                                                                   |
| ------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | ------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| **Line breaks lost:** the Windows driver sent a newline as a Unicode character and apps such as Notepad dropped it              | T1 spoken, T7 typed, T7 spoken; 18 of 98 typing steps had a newline, all wrong | Recording: "12345678910", "12345done"                                           | Fixed after the round (4861db8), **not tested live**                                                     |
| **False "target changed":** for typing and key presses the check compares the **whole screen**, and stops if 0.3% of it changed | T3 typed (4), T5 typed and spoken, T1 spoken and others, **16 in total**       | `target_change` in the log, mostly on typing and keys with no approval involved | **Not fixed** (we decided to stop fixing)                                                                |
| **Model reports success without checking**                                                                                      | T2 spoken, T4 typed, T4 spoken, T7 spoken                                      | Reply does not match the final screen                                           | Model behaviour, not addressed                                                                           |
| **Keeps trying unsupported keys:** Alt+F4 11 times, F2 5 times                                                                  | Almost every task                                                              | `tool_call_rejected` in the log                                                 | Rejection message improved (3e4d699) but it still tried; it always switched approach and never got stuck |
| **Carry on starts over:** the new session does not know which steps already ran                                                 | T2 typed, T7 typed                                                             | Log: apps reopened and text retyped after Carry on                              | Not fixed                                                                                                |
| **Notepad restores unsaved text from last time**                                                                                | T2 typed (result appended to old text)                                         | Recording                                                                       | Test setup: turn off session restore in Notepad                                                          |
| **What was heard is not logged:** no record of what Gemini heard                                                                | T2 spoken: can't tell mishearing from mistyping                                | Log has only the model's replies                                                | Not fixed                                                                                                |

## 3. Earlier rounds

| Round                                                 | Result                                 | Notes                                                                                                                                                        |
| ----------------------------------------------------- | -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Gemini Live typed (2026-12-18, before most fixes)     | 3/7                                    | T1, T2, T6 passed                                                                                                                                            |
| Local Qwen4 typed                                     | Only T1 tested, passed                 |                                                                                                                                                              |
| Local Qwen4 spoken (after fixing speech segmentation) | 1/7 (untested tasks count as failures) | The recogniser heard noise as Spanish sentences that interrupted the task; the OpenAI-compatible route did not remember steps already run; 3 to 5 s per step |

## 4. Root causes of the failures

1. **The harness (most failures):** false "target changed" pauses, lost line breaks, the approval prompt hidden behind other windows, a refused step ending the task. These are harness and driver problems, not model mistakes. We fixed a batch, but each fix uncovered the next one.
2. **The model can't see clearly:** a 3440-wide screen is scaled to 1440 wide, at most one frame per second. It can't tell which Excel cell is selected or where the cursor is, so cells shift and the bold selection is wrong.
3. **The model reports success without checking:** 4 times this round. A user who only listens to it would think the task was done.

Underneath all three is **the turn-based inference method**: every step is "act, wait for the result and a new screenshot, decide". That is why each step takes 1 to 1.5 s and why the model often acts on a screen that is already out of date (typing into the wrong place, retyping, missing a dialog that just opened). We did not change it, because Gemini Live does not allow it; Skydive shows that changing it, with the same model, makes steps 17 to 26 times faster at the same accuracy. So it would fix the speed and the stale view, while causes 1 to 3 still need their own fixes ([how it could be done](skydive-vs-gemini.md#can-it-be-replicated)).

The model's reasoning itself is not weak: it notices mistakes and tries another way (it changed approach after every refusal; in T7 it kept looking for a way to separate the numbers).

## Recording

A [3-minute cut](https://drive.google.com/file/d/1bGl5jf5oRoCniAoVZcpQCZyL2dAPyYbC/view?usp=sharing) shows nine of these clips, successes and failures, with each result captioned. The recording is **14 min 54 s, longer than the 3-minute limit.** To show what really happens, all seven tasks ran once typed and once spoken, and failures and retries were kept. A 3-minute cut could only show the successful parts and would suggest a much higher success rate, so we did not cut it. Jump to each task:

| Time  | Task                                                | Result                                 |
| ----- | --------------------------------------------------- | -------------------------------------- |
| 0:07  | T1 typed (second run)                               | Pass                                   |
| 0:33  | T2 typed                                            | Partial                                |
| 1:32  | T3 typed (Word)                                     | Partial                                |
| 2:32  | T4 typed (Excel)                                    | Fail                                   |
| 3:12  | T5 typed (File Explorer)                            | Fail                                   |
| 4:17  | T6 typed                                            | Pass                                   |
| 4:56  | T7 typed (two "you took over" pauses, two Carry on) | Fail (line breaks lost)                |
| 7:17  | T1 spoken                                           | Fail (line breaks lost)                |
| 8:43  | T2 spoken                                           | Fail (garbage, false success)          |
| 10:17 | T4 spoken (Excel)                                   | Fail (false success)                   |
| 11:39 | T5 spoken                                           | Fail ("target changed")                |
| 12:56 | T6 spoken                                           | Pass                                   |
| 13:58 | T7 spoken                                           | Fail (line breaks lost, false success) |

No Mac was available, so there is no Mac recording.

## Why local models were not fully tested

The recorded round used Gemini Live only. Earlier rounds with a local model (Qwen4 35B-A3B with local speech recognition) are above: 3 to 5 s per step, the recogniser heard noise as Spanish sentences and treated them as new commands, and the OpenAI-compatible route did not remember steps already run. Until those are fixed, another full round would not tell us much, so we did not rerun it.
