# Where Traidy's Live and Stop buttons connect

Search `app/main.js` for `TRAIDY` to find the three places.

| Traidy button          | Function in `app/main.js`              | What it does today                                                                                                                                                                                 |
| ---------------------- | -------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Live** (spoken task) | `startListening(requested, automatic)` | Connects the chosen model (`connect()`), shares the primary screen and the microphone, and waits for the user to speak. The bar's microphone button reaches it through the `voice` IPC handler.    |
| **Live** (typed task)  | `run(input)`                           | Takes the request as text, connects the model if needed and starts the task. The bar's text box reaches it through the `command` IPC handler.                                                      |
| **Stop**               | `stop(message)`                        | Ends screen and microphone sharing, closes the live model session, cancels the action in progress and releases the keyboard and pointer. Stop in the bar, the tray and Esc call the same function. |

Every action, whichever button started it, goes through the same check, `guard.before()` in `app/controls/guard.js` (allow, ask or refuse), and is written to the append-only log in `app/action-log.js`.

## Not done yet

These functions live in the Electron main process next to the window code. They are not yet a separate module with its own `start()` and `stop()`. To merge into Traidy, move `connect()`, `startListening()`, `run()`, `stop()` and the state they share (`live`, `voice`, `busy`, `epoch`) into one module, and have the bar's IPC handlers call that module just as Traidy's buttons would. We marked the spot rather than making this change, because it touches most of `app/main.js`.
