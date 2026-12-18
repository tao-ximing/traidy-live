# Traidy Live

A live desktop agent prototype for Traidy, built on [Opensky](https://github.com/saadkamal/opensky) 0.9.1 (MIT). Press Live, say or type a task, and it opens apps, clicks and types with a visible pointer while Gemini Live watches the screen. It asks before sensitive actions, stops the moment you type, press **Stop** or **Esc**, and writes every action to an append-only, hash-chained log.

**Where it stands:** on Windows it completes simple tasks; multi-step tasks mostly fail. In the recorded round, typed tasks passed 2 of 7 (2 more partly done) and spoken tasks 1 of 7. Mac was not tested.

## Start it

```powershell
git clone https://github.com/tao-ximing/traidy-live; cd traidy-live; npm ci --ignore-scripts
npm start
```

The same two commands work on Mac. Set `GEMINI_API_KEY` first (see [settings.example.env](settings.example.env)) or paste the key in Settings. Prerequisites, permissions for each platform and the tested versions: **[Quick start](report/quick-start.md)**.

## The report

| Deliverable                                  | Markdown                                                                                           | PDF                               |
| -------------------------------------------- | -------------------------------------------------------------------------------------------------- | --------------------------------- |
| Comparison and recommendation (≤2 pages)     | [comparison.md](report/comparison.md)                                                              | [PDF](report/pdf/comparison.pdf)  |
| Safety requirements (1 page)                 | [safety.md](report/safety.md)                                                                      | [PDF](report/pdf/safety.pdf)      |
| Quick start, Mac and Windows                 | [quick-start.md](report/quick-start.md)                                                            | [PDF](report/pdf/quick-start.pdf) |
| What we didn't check or couldn't solve       | [not-checked.md](report/not-checked.md)                                                            | [PDF](report/pdf/not-checked.pdf) |
| Where Traidy's Live and Stop buttons connect | [traidy-hook.md](report/traidy-hook.md), and search `app/main.js` for `TRAIDY`                     |                                   |
| Recording, 3-minute cut                      | [Google Drive](https://drive.google.com/file/d/1bGl5jf5oRoCniAoVZcpQCZyL2dAPyYbC/view?usp=sharing) |                                   |
| Recording, full 14 min 54 s                  | _link to be added_                                                                                 |                                   |

Appendices: [full test report](report/appendix/test-report.md) · [what we changed and why](report/appendix/changes.md) · [Skydive vs. Gemini Live, and whether it can be replicated](report/appendix/skydive-vs-gemini.md)

## Results in one table

| Task                                    | Typed                   | Spoken                                      |
| --------------------------------------- | ----------------------- | ------------------------------------------- |
| T1 Notepad, three lines                 | Pass                    | Fail (line breaks lost)                     |
| T2 Calculator 128 × 37 into Notepad     | Partial                 | Fail (garbage typed, model claimed success) |
| T3 Word, title in bold                  | Partial                 | Not run                                     |
| T4 Excel table and sum                  | Fail                    | Fail (model claimed success)                |
| T5 File Explorer, new folder and rename | Fail                    | Fail                                        |
| T6 Read the display scale               | Pass                    | Pass                                        |
| T7 Change of mind halfway               | Fail (line breaks lost) | Fail (model claimed success)                |

Judged from the final screen in the recording, not from what the model said. Details and evidence: [test report](report/appendix/test-report.md).

## Recommendation

1. **If this feature is not urgent, pause** and adopt OpenAI's Windows Skydive or a mature open-source project when it arrives.
2. **If only a few specific apps need driving, use a CLI, an API or MCP** instead of looking at the screen and clicking.
3. **If general screen control is needed now, build our own:** reuse Opensky's safety layer and change how the model runs inference, so frames and speech stream in while it generates actions, as Skydive does, instead of "act, wait for a screenshot, think". That fixes speed and the stale view. The harness blocking correct actions, a screen too small to read and unverified "done" still need their own fixes.

Reasons: [comparison and recommendation](report/comparison.md).

## What we changed in Opensky

Sixteen changes, each with a regression test (781 tests pass with `npm run check`): an append-only action log, opening any Start-menu app, handing new dialogs back to the model, sending each new screen as its own turn, fewer false "target changed" pauses, refused steps handed back instead of ending the task, reworked local speech segmentation, the approval prompt kept on top, Live and Stop hooks marked, and more. [Full list](report/appendix/changes.md).

## Licence

MIT, as Opensky. See [LICENSE](LICENSE). Opensky's original README is kept as [OPENSKY-README.md](OPENSKY-README.md).
