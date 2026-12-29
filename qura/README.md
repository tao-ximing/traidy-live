# qura：照 Qura 的做法，让一个模型自己听、看、动手

和 `mini` 是两种干活方式。`mini` 是程序带着模型走：截图、问下一步、执行，再截图。这里是模型自己做主：Gemini Live 一直连着，听你说话、看屏幕，自己决定点哪里、什么时候去问会思考的那个（Gemini 4 Helium）、什么时候算做完；程序只管执行、报告结果、拦下危险的。

实验，2026-12-25 停在这里（`docs/踩坑记录.md` 第二十六节）。启动：`start.cmd --brain gemini-live`，要有 `GEMINI_API_KEY`。开着的时候声音和画面一直发给 Google。怎么运作、真机上测出什么：`docs/ARCHITECTURE.md` 的 “A model that operates by itself”。

| 文件 | 管什么 |
|---|---|
| `plug.py` | 插进 `mini`：把 `mini` 的一次会话借给这一套用 |
| `operator_bridge.py` | 总调度：声音、画面、文字送上去，模型要做的事送下来 |
| `gemini_line.py`、`adviser.py` | 连 Gemini Live；问负责思考和找位置的模型 |
| `operator_words.py` | 给模型的说明和工具 |
| `live_operator.py` | 每一步能不能做、做得怎么样、什么时候算完 |
| `operator_steps.py`、`operator_hands.py` | 有哪些动作；怎么执行，怎么看有没有效果 |
| `operator_aim.py`、`operator_places.py` | 没名字的东西在画面里怎么找；找到过的地方记下来 |
| `operator_rules.py` | 发送、删除、付款前先问 |
| `windows_text.py`、`screen_text.py` | 把窗口读成文字，按名字找按钮 |
| `windows_takeover.py` | 发现用户自己动了鼠标键盘 |
| `no_ears.py` | 启动时不装本机的语音识别 |
| `tests` | 测试，不用模型、屏幕和鼠标；`bash test.sh` 会一起跑 |

**和 `mini` 的分界**

- 借 `mini` 的：小条、鼠标键盘、边界检查（`voice/protect.py`）、命令检查、文件备份、日志。改了 `mini` 的这些，这里也跟着变。
- `mini` 不认识这个目录，只留一个插口 `skydive_session.OPERATORS`；`voice/mini_serve.py` 启动时调用 `plug.py` 插上。没插上时选这种模型，会被拒绝。
- 还在外面的：模型列表（`voice/brains.py`）、换模型时跟着走的几个设置、`runtime.py` 里借出命令和备份的三个函数（`operator_*`）、`pointing.py` 和 `pointer.py`（Holo 找字，`mini` 自己也用）。

**来源**：做法、给模型的说明和几处等待时间改写自 [Qura](https://github.com/buuzzy/Qura)（`5cf7495`，Copyright 2026 buuzzy，Apache License 2.0，见 `LICENSE`）。它只有 Mac 版；这里的代码是重写的，不是原版，也不由它的作者维护。
