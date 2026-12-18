# Safety requirements

## What leaves the computer and where it goes

| Model                                                           | What is sent                                                                                             | Where                                                                                                                 |
| --------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Gemini Live (what we tested)                                    | Microphone audio, the primary screen (at most 1 frame per second, 1440-wide JPEG), and anything you type | Google (`generativelanguage.googleapis.com`). **While a session is open it keeps sending, even when you are silent.** |
| ChatGPT, OpenAI, OpenRouter and other APIs                      | One screenshot per step and your text or speech                                                          | That company                                                                                                          |
| A local model (for example Qwen4 with local speech recognition) | Nothing leaves the computer                                                                              | `127.0.0.1` only                                                                                                      |

- Keys stay on the computer (OS encrypted storage or an environment variable), are removed from the process environment at startup and are never passed to child processes or logged.
- The action log stays local: `%APPDATA%\Opensky\logs\actions.jsonl` (Mac: `~/Library/Application Support/Opensky/logs/`). Secrets are stripped and screenshots are recorded by size only, never their contents.

## What it can do without asking

- By default, ordinary clicks, typing and shortcuts run directly (Settings can ask before every one).
- **It always asks first** before paying or ordering, deleting, sending, posting or sharing, moving or renaming files, running commands, installing or accepting terms, and recording. Paying and deleting must be approved with a click or a key, not by voice.
- **Every action goes through one check**, `guard.before()`: allow, ask or refuse. A step outside the tool definition is refused and nothing in that batch runs. No timer, model reply or synthetic event can press Allow.

## How a person stops it

- **Stop** (bar or tray) or **Esc**: ends screen and microphone sharing, closes the model session, cancels the action in progress and releases the keyboard and pointer. Pressing Esc again within a second hides the bar.
- **Typing stops it at once**, and so does moving focus back to the bar. Moving the mouse does not, because it uses its own blue pointer.

## Security checks we ran

- `npm run check` on every change: formatting plus 781 offline tests, including that an approval cannot come from a timer, the model or a synthetic event, that a whole batch is validated before the first action, and that no input is sent after a takeover.
- `npm run log:verify`: checks the log's hash chain, so an edited, deleted or reordered line is detected.
- Manual review of input control (`native.js`, `input-guard.js`, `controls/`) and data flow (`gemini*.js`, `providers.js`).
- **Not run:** the dependency audit (`npm run audit:deps`) and packaging (`npm run pack`).

## Risks that remain

1. **Asking first depends largely on the model's own label.** A button Opensky can name ("Don't save", "Delete", "Send") always prompts; otherwise it trusts the model, and **71 of 82 clicks (87%) had a target it could not name**. Asking on every unnamed target would add about 68 prompts per round, so we did not. The same "Don't save" button was once prompted and once clicked without asking.
2. **The model reported success that did not happen** 4 times in the recorded round.
3. Text on screen (web pages, email) can steer the model; the prompt says to treat it as data, which is no guarantee.
4. Focus can still change in the brief moment between the check and the key press.
5. Local speech recognition hears noise as commands (3 times in testing). At the default level this could trigger an unwanted click.
