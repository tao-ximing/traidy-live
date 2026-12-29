# traidy-live

用语音指挥 Windows 电脑：说一句话，它用命令、鼠标和键盘把事情做完。默认听、想、做都在本机，屏幕和声音不出这台电脑；也可以在小条上换成云端模型，那时截图和文字会发给它的服务商，声音仍在本机转成文字；只有 Gemini Live 例外：它自己听、自己看，开着的时候声音和画面一直发给 Google。

底子是 [MiniSkydive](https://github.com/MiG-NJU/MiniSkydive)，换成本地的 Qwen4 和我们自己的听写。文件、文档、表格、幻灯片和代码先用命令做，只有屏幕才能做的事才动鼠标键盘。

| 目录 | 是什么 |
|---|---|
| `start.cmd` | 双击启动 |
| `voice` | 启动、听写、本地模型、模型列表、边界检查（哪些窗口不能碰） |
| `mini` | 我们改过的 MiniSkydive（上游 `71742ef`，Apache 2.0）：看屏幕、下命令、动鼠标键盘、小条。改动见 `mini/CHANGES.md`，v0.36 以前的每处改动在 `mini/patches` |
| `qura` | 另一种干活方式，照 [Qura](https://github.com/buuzzy/Qura) 做的：模型自己听、看、动手。只有选 Gemini Live 才用到，实验，见 `qura/README.md` |
| `docs` | 结构、改动记录、踩坑记录、语音方案 |
| `eval` | 五十道难题的评测，运行时用不到，见 `eval/README.md` |

说话操作电脑只靠 `voice` 和 `mini`，选 Gemini Live 时加上 `qura`。`voice` 和 `mini` 里各有一个 `.venv`（Python 环境），各目录的 `runtime` 是运行记录，里面有整屏截图和录音；这些只在本机，不在仓库里。

## 启动

- **语音操作电脑**：双击 `start.cmd`。说“停”或“等一下”就停，说“继续”接着做，按 Esc 也停；关掉小条就全部结束。
- **换模型**：点小条上的模型名字，随时换。橙色表示截图会发出去；换到云端模型时从空对话开始，之前说过的和看过的不会带过去。云端的只在有 key（环境变量 `DEEPSEEK_API_KEY`、`GEMINI_API_KEY`）时出现。启动时直接指定：`start.cmd --brain qwen-live`，名字见 `voice/brains.py`。

- **Gemini Live**（v0.38，**实验，2026-12-25 停在这里**：在 DOTA 2 上试过三次，前两次点不准，改了找位置的办法后第三次点到的都对，但慢；之后改快了一些，没再进游戏试）：`start.cmd --brain gemini-live`，不加载任何本地模型。Gemini Live 边听边看边动手，难的问题去问 Gemini 4 Helium；有名称的控件按名称点；游戏、图标这类没有名称的，由 Gemini 4 Helium 在画面里找，第一次找要等 3 到 6 秒，画面没变时再点同一个就不用再找。发送、删除、购买前先问你；你动一下鼠标或键盘它就停。麦克风和屏幕开着就在计费，动起手来花得快（那次两分钟，记录里算出约 0.75 美元，之后给它的记忆加了上限）。小条上说花费到了上限时，去 [Google AI Studio 的 Spend 页面](https://aistudio.google.com/spend) 调。这样启动时小条上换不回千问，要换就重新双击 `start.cmd`。

- **云端模型加上本机的 Holo**（v0.39，**实验，2026-12-25 停在这里，没在真机上用过**；试过哪些、为什么停，见 `docs/踩坑记录.md` 第二十六节）：Holo 是个小模型，只负责“这几个字在画面的哪里”，占约 5.8 GB 显存。用下面任何一条启动，小条的菜单里就有全部云端搭配，可以随时切换着比，不用重启：

  | 启动 | 谁做决定 | 带字的东西 | 头像、图标 |
  |---|---|---|---|
  | `start.cmd --brain deepseek+holo` | DeepSeek | DeepSeek 点，Holo 核对 | DeepSeek |
  | `start.cmd --brain live+holo+helium` | Gemini Live | Holo 找，找不到再问 Helium | Helium |
  | `start.cmd --brain live+holo` | Gemini Live | Gemini Live 点，Holo 核对 | Gemini Live |
  | `start.cmd --brain helium+holo` | Gemini 4 Helium | Helium 点，Holo 核对 | Helium |

  Holo 找英文字很准，找中文小字时好时坏（看页面，一半到九成）；它指的地方要读到那几个字才会采用。

它能点你的浏览器和 Steam。聊天、邮件、笔记和终端里不点也不打字；命令只按字面检查，**不是隔离**，挡不住所有写法。

## 从头装

只在一台机器上用过（Windows 11、NVIDIA 显卡、31 GB 内存），换一台没有试过。需要 Anaconda 的 Python、Python 3.13、Git、Basalt 0.7.3 引擎和 `llama-server`（启动方式在 `voice/run.py`）。在 Git Bash 里：

```bash
git clone https://github.com/tao-ximing/traidy-live && cd traidy-live
py -3.13 -m venv mini/.venv && mini/.venv/Scripts/python -m pip install -e "mini[dev]"
py -3.13 -m venv voice/.venv && voice/.venv/Scripts/python -m pip install python-docx openpyxl python-pptx pypdf pillow pywin32 xlsxwriter
~/anaconda3/python -m pip install -r voice/requirements.txt
bash test.sh
```

模型不在仓库里。`voice/config/models.yaml` 写用哪些，名字到文件的对照在 `~/work/models/registry.yaml`（用 `MODEL_STORE` 换位置）。引擎的位置可以用 `BASALT_DIR` 和 `LLAMA_SERVER` 指定。

## 先看哪份文档

- 现在怎么运作：`docs/ARCHITECTURE.md`
- 试过什么、错在哪：`docs/踩坑记录.md`，动手改之前先看
- 每次改动：`docs/CHANGELOG.md`
- 语音是怎么设计的：`docs/语音方案.md`
- 还没做的两件事：`docs/接下来.md`

## 以前的版本

- 这个仓库原来放的是 Traidy Live 原型和报告（基于 Opensky），整份在 [`4a7f058`](https://github.com/tao-ximing/traidy-live/tree/4a7f058)。
- 2026-12-25 以前分成 `desk-next`、`desk-agent`、`mini` 几个仓库。它们的完整历史（包括标签 `before-cleanup-2026-12-24`）是本机备份目录里的 `*-full-history-2026-12-25.bundle`，用 `git clone 文件名` 打开。旧外壳已经删掉，要看也在那里。
- 旧记录只留了文字，在同一个备份目录的 `traidy-old-*-2026-12-25.zip`；截图和声音没有留。
- 参考过、已移走的项目：[freefall](https://github.com/walidboulanouar/freefall) `67d3757`、[opendive](https://github.com/BOT-HARI-01/opendive) `26b1948`、[openskydive](https://github.com/wr-web/openskydive) `2fc5d9d`。

## 别人的代码

- `mini`：MiniSkydive，Apache 2.0，许可证在目录里。
- `voice/vendor/comtypes`：MIT，许可证在旁边的 `dist-info` 里。
- [Qura](https://github.com/buuzzy/Qura)（`5cf7495`，Apache 2.0）：`qura` 的做法和提示词改写自它，许可证在目录里。它只有 Mac 版，代码是我们重写的。
