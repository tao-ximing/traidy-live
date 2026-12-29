# eval：五十道难题

让模型在真的桌面上做五十件事（Excel、Word、PowerPoint、VS Code、浏览器、文件、画图、游戏），做完由程序读最后的文件和网页判分，不看它自己怎么说。说话操作电脑用不到这个目录。

题目见 [难题50.md](难题50.md)，每题的原话和早期成绩见 [题目和成绩.md](题目和成绩.md)，结论见 [踩坑记录](../docs/踩坑记录.md)。

## 怎么跑

```bash
cd eval
~/anaconda3/python -X utf8 evaluate.py 这次的名字 c_tests,f_tidy q4
```

- `q4`：本机的 Qwen4 加 `../mini`，什么都不外发。不写 `q4` 就用 DeepSeek，**整屏截图和命令的输出会发给它**，还要先设 `DEEPSEEK_API_KEY` 和 `SKY_SOURCE`（一份 MiniSkydive，例如 `../mini`）。
- 会占用整个桌面：屏幕改成 1920x1080，你的窗口先最小化，跑完都改回来。开跑前关掉自己的 Excel、Word、PowerPoint、VS Code 和画图。动一下鼠标或键盘就停。
- 每题最多 10 分钟。同一个名字再跑一次，只补没做完的题。
- 看结果：`report.py 名字` 出表，`look.py 名字 题号` 看每一步。记录在 `runtime/名字/题号`，题目文件在 `bench`，两处都有整屏截图，不进 git。

## 文件

| 文件 | 做什么 |
|---|---|
| `evaluate.py` | 入口：启动模型和 MiniSkydive，一题一个进程 |
| `attempt.py` | 做一道题：摆好文件、交给模型、判分、收拾 |
| `sky.py`、`fenced_server.py` | 接 MiniSkydive 的每个命令；它的命令行只能碰题目的文件夹 |
| `desk.py`、`edge.py`、`file_box.py`、`person_watch.py` | 桌面上的边界：不碰你的窗口、文件夹和文档，浏览器只用单独的空白 Edge |
| `base.py`、`excel.py`、`docs.py`、`files.py`、`web.py`、`games` | 题目和判分 |
| `candidates.py` | 另一件事，不属于五十题：不用大模型，只靠检测和文字识别，要点的东西在不在清单里 |
| `prove.py`、`prove_web.py` | 检查判分本身：没做时必须不过，做对了必须全过（会打开 Office） |

`../voice/vendor/comtypes` 是别人的代码（MIT，许可证在旁边的 `dist-info` 里），用来读屏幕上的控件。
