# traidy-live

用语音指挥 Windows 电脑：说一句话，它用命令、鼠标和键盘把事情做完。默认听、想、做都在本机，屏幕和声音不出这台电脑；也可以在小条上换成云端模型，那时截图和文字会发给它的服务商（声音始终在本机转成文字）。

现在的主线是 `desk-next/mini_voice.cmd`：以 [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive) 为底子，换成本地的 Qwen4 和我们自己的听写。文件、文档、表格、幻灯片和代码先用命令做，只有屏幕才能做的事才动鼠标键盘。

| 目录 | 是什么 |
|---|---|
| `desk-next` | 主线：语音启动、本地模型、边界检查、五十道难题的评测 |
| `mini` | 我们改过的 MiniSkydive（上游 `71742ef`，Apache 2.0），改动见 `mini/CHANGES.md` |
| `desk` | 设计文档；`mini-patches` 是 `mini` 的改动，一处一个补丁，按顺序 |
| `desk-agent` | 旧的云端大脑路线，已封存；保护名单、接管检测、测试 Edge、面板仍被 `desk-next` 使用 |

下面这些只在本机，不在仓库里：

| 目录 | 是什么 | 怎么来 |
|---|---|---|
| `miniskydive-latest` | MiniSkydive 原样，`mini` 借用它的 Python 环境 | 见“从头装” |
| `miniskydive` | 12-19 版加我们的改动，旧语音外壳和评测用 | 上游 `bb66330` 加 `desk/miniskydive-old.patch` |
| `bench` | 评测时生成的题目文件，和给 AI 单独用的 Python（`_sky_py`） | 见“从头装” |
| 各目录的 `runtime` | 运行记录，里面有整屏截图和录音 | 运行时生成 |

## 启动

- **语音操作电脑**：双击 `desk-next/mini_voice.cmd`。说“停”或“等一下”就停，说“继续”接着做，按 Esc 也停；关掉小条就全部结束。
- **换模型**：点小条上的模型名字，随时换。橙色表示截图会发出去；换到云端模型时从空对话开始，之前说过的和看过的不会带过去。云端的只在有 key（环境变量 `DEEPSEEK_API_KEY`、`GEMINI_API_KEY`）时出现。启动时直接指定：`mini_voice.cmd --brain qwen-live`，名字见 `desk-next/brains.py`。
- 旧的精简外壳：双击 `desk-next/live_desktop.cmd`
- MiniSkydive 加 DeepSeek（**整个屏幕会发给 DeepSeek**）：在 Git Bash 里运行 `desk-next/sky_app.sh`，需要 `DEEPSEEK_API_KEY`

它能点你的浏览器和 Steam。聊天、邮件、笔记和终端里不点也不打字；命令只按字面检查，**不是隔离**，挡不住所有写法。

## 从头装

只在一台机器上用过（Windows 11、NVIDIA 显卡、31 GB 内存），换一台没有试过。需要 Anaconda 的 Python、Python 3.13、Git、Basalt 0.7.3 引擎和 `llama-server`（启动方式在 `desk-next/run.py`）。在 Git Bash 里：

```bash
git clone https://github.com/tao-ximing/traidy-live && cd traidy-live
git clone https://github.com/MiG-NJU/MiniSkydive miniskydive-latest && git -C miniskydive-latest checkout 71742ef
py -3.13 -m venv miniskydive-latest/.venv && miniskydive-latest/.venv/Scripts/python -m pip install -e "miniskydive-latest[dev]"
py -3.13 -m venv bench/_sky_py && bench/_sky_py/Scripts/python -m pip install python-docx openpyxl python-pptx pypdf pillow pywin32 xlsxwriter
~/anaconda3/python -m pip install -r desk-next/requirements.txt
```

模型不在仓库里。`desk-next/config/models.yaml` 写用哪些，名字到文件的对照在 `~/work/models/registry.yaml`（用 `MODEL_STORE` 换位置）。引擎的位置可以用 `BASALT_DIR` 和 `LLAMA_SERVER` 指定。

## 先看哪份文档

- 现在怎么运作：`desk-next/ARCHITECTURE.md`
- 试过什么、错在哪：`desk-next/踩坑记录.md`，动手改之前先看
- 每次改动：`desk-next/CHANGELOG.md`
- 语音是怎么设计的：`desk/语音方案.md`

## 以前的版本

- 这个仓库原来放的是 Traidy Live 原型和报告（基于 Opensky），整份在 [`4a7f058`](https://github.com/tao-ximing/traidy-live/tree/4a7f058)。
- 2026-12-24 清理前的代码，在本机 `desk-next`、`desk-agent`、`miniskydive` 三个仓库里都打了标签 `before-cleanup-2026-12-24`。
- 参考过、已移走的项目：[freefall](https://github.com/walidboulanouar/freefall) `67d3757`、[opendive](https://github.com/BOT-HARI-01/opendive) `26b1948`、[openskydive](https://github.com/wr-web/openskydive) `2fc5d9d`。

## 别人的代码

- `mini`：MiniSkydive，Apache 2.0，见 `mini/LICENSE`。
- `desk-agent/input_guard.py` 移植自 [Opensky](https://github.com/saadkamal/opensky)，MIT，见 `desk-agent/LICENSE-opensky`。
- `desk-agent/vendor/comtypes`：MIT，许可证在旁边的 `dist-info` 里。
