# 封存记录：云端大脑 + 本地感知路线（2026-12-19 → 2026-12-20）

**状态：封存。** 2026-12-20 决定换方向：走单一模型路线，改本地模型的推理方式，让它直接处理连续的视频流和语音流（参考 Skydive 那张图：画面和声音一直流进去，模型在流里随时出动作），外壳只提供足够多的快捷工具。
封存原因：Gemini 规划、一轮一张截图的结构本质上是回合制，再怎么压延迟也到不了流式处理。

代码、文档都原样保留，git 标签 `archive/cloud-brain-v1.8`。逐版本的细节看 [CHANGELOG.md](CHANGELOG.md)，数据流和安全边界看 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，调研看 [docs/research-2026-12-19.md](docs/research-2026-12-19.md)。本文件只做总结：做到了哪、学到了什么、哪些能带走。

---

## 1. 这条路线是什么

```
截图(5 fps) ─┐
UIA 元素清单 ─┼─> Gemini 3 Flash（流式回复，先出动作）─> 执行器（安全检查）─> SendInput
OCR(后备)   ─┤        ↑ 出问题时换强模型                     ↑ 借来的指针、接管检测
语音收件箱  ─┘        └─ 每轮一次 HTTP 调用（这就是回合制的根）
```

- 主入口 `stream_agent.py`；大脑 `brain_stream.py`；执行 `executor.py`；感知 `senses.py`、`uia_elements.py`、`uia_text.py`；安全 `protect.py`、`input_guard.py`。
- 点击定位四级：UIA 编号 → OCR 文字 → 大脑给的坐标 → Holo 定位。K4 测试 31 次点击里 28 次走 UIA 编号，3 次大脑坐标，OCR 和 Holo 0 次。
- 本地服务：Holo 3.1 4B Q8（llama-server，端口 18090），PP-OCRv6 small（端口 18093）。实际几乎没被主流程用到。

## 2. 结果

| 测试 | 版本 | 老 12 题平均 | 新 10 题平均 | 大脑轮数 | 正确 |
|---|---|---|---|---|---|
| v0 | 回合制 | 每步 4.1–4.4 s | — | — | T1–T7 全对 |
| J1/J2 | v1.7 | 43.9 s | 24.4 s | 164 | 20/22（修了 X2、N7 后） |
| K1 | v1.8 初版 | 37.2 s | 20.0 s | 133 | — |
| K3 | v1.8 | 25.1 s | 19.2 s | 105 | 18/22 |
| K4 | v1.8 | 31.6 s | 21.1 s | 124 | 17/22 |
| H2 | 实验：Gemini 拆一次 + 流式 Holo 4B 执行 | — | — | 每题 1 次 | 5/10 |

- v1.8 提速 30–40%，但快模型判断失误多，准确率掉了 2–3 题。没修完的：N1 多按一次等号、N7 复核绕圈放弃、W6 连续三轮不出动作、N9 读了副屏分辨率、W5 把答案写在 say 里。
- 流式 Holo 实验：每步决策 0.4–0.65 s，但端到端不比 Gemini 快；错在计算器按钮点错、加粗范围错、Excel 单元格点不准、卡住不会换办法。

## 3. 测得的、以后还用得上的数字

- **Gemini 普通接口**：首 token 1.5–1.9 s（快模型），2.5–3.3 s（强模型）；澳洲到 Google 往返下限约 1.0–1.2 s；思考档位 none/minimal/low 没区别；每张截图 +0.3 s。
- **Gemini Live**：决策 0.5–1.8 s，插话后 0.3–0.9 s 有反应；但只能输出语音，单独发视频帧时会漏看弹窗（见 CHANGELOG v1.1）。
- **llama-server 上的 Holo 3.1 4B（RTX 5070 Ti 16 GB）**：
  - 对话只追加、不改旧消息，前缀缓存一直命中：每步只算新图（1280×560 约 700 token）+ 短动作，0.4–0.65 s。
  - 改动旧消息（旧版 `holo_step.trim_images`）会让缓存失效、整段重算：约 4.2 s。**这是流式路线最直接相关的一条。**
  - 每帧只输出一句话的观察：960 宽 0.27 s，1280 宽 0.34 s。
  - 又高又窄的窗口按宽度缩放会把图撑大、撑爆 16k 上下文，要按面积限。
- **等待才是大头**：一步 1.5 s 里模型只占 0.5 s，其余是等画面稳定（上限 0.8–2 s）和执行。流式路线里"每步等画面静止"这件事本身就该去掉。
- **UIA**：读一个大网页约 1 s；元素清单按编号点击几乎不会点偏。网页正文在 Edge 里 UIA 能读到（find_text）。

## 4. 能带到新路线的东西（外壳的"快捷工具"和安全层）

这些和"模型怎么推理"无关，换成单一流式模型后照样能用：

- `input_guard.py`：照搬 Opensky 的接管方式。借用指针（移过去、ClipCursor 钉住、核对、操作、还回原处），每 45 ms 轮询按键，人一按键或按鼠标就算接管。**不要再用低级键盘鼠标钩子**，模型忙的时候会卡死用户输入。
- `protect.py`：受保护进程名单（微信、Steam、Notion、用户的 Chrome、Claude 等），查不到时按受保护处理。
- `executor.py` 的检查：输入前核对前台窗口和允许名单、购物刹车、只读刹车、保存键刹车；不能执行的动作回 `NOT RUN`（什么都没按）而不是直接刹停。
- 工具：`open_app`（按 AppID 启动）、UIA 元素清单 + 按编号点击/选择、`find_text`（读整页文字，等页面长度稳定）、`wait_for`（等某段文字出现）。
- `bench.py`：22 道题（12 道老题 + N1–N10 新题），带标准答案和收尾检查；新路线可以直接拿来对比。
- `holo_stream.py`：只追加的对话 + 按 token 预算重开，是"给本地模型持续喂帧"的最小样例。

## 5. 走不通 / 被推翻的（总表）

- 本地 Qwen3 4B/8B 当大脑：看得到 UIA 写着"不是粗体"还说已加粗（v0 前）。
- Holo 4B 单独做多步任务：开软件被拦、加粗只加一半、做完不检查（v0 前，H2 又验证了一次）。
- OCR 认粗体、整屏 OCR 塞给大脑：都不行。
- 低级输入钩子做接管检测：会冻住用户输入（v1.7 前）。
- 换更新的 Flash 提速：更慢。
- Gemini 规划 + 小模型执行：执行模型不会自检，规划模型看不到过程，两头都弱（H2）。
- **整条云端大脑路线**：每轮一次 HTTP 调用，结构上是回合制，到不了流式（本次封存的原因）。

## 6. 新路线的起点（还没开始，只是记下线索）

- openskydive（我们最早参考的项目）就是这个方向：Holo 3.1 4B 加 LoRA 的连续模式，在虚拟桌面上 10/10 完成键盘任务、配独立语音识别 6/10，作者说真实桌面没验证过。用 SGLang/vLLM（Windows 上要走 WSL2）。先读它的代码再动手。
- 模型能力要够：ScreenSpot-Pro 上 4B 档位约 57 分（第三方实测 Holo2-4B），35B-A3B 档约 71–80 分；OSWorld-Verified 上开源通用模型已经到 84%（Qwen3.8-27B，厂商自报）。16 GB 显存是约束。
- benchmark 去哪查：ScreenSpot-Pro https://gui-agent.github.io/grounding-leaderboard/ 、OSWorld https://os-world.github.io 、Windows 场景看 WindowsAgentArena。Hugging Face 上这类模型都归在 Image-Text-to-Text，benchmark 挂在数据集页（如 likaixin/ScreenSpot-Pro）。

## 7. 收尾状态和遗留

- 本地 Holo（18090）和 OCR（18093）服务已停。重启：`start_services.sh`。
- `runtime/` 约 1.5 GB，不在 git 里，里面有整屏截图（只开了测试窗口，但仍是用户桌面的截图），等用户决定是否删除。
- 测试用 Edge（`runtime/edge-test-profile`，PID 在 `runtime/test_browser.pid`）。
- 测试文件夹 `Documents\opensky-test-2`、`OneDrive\Documents\opensky-test-b2`：已于 2026-12-24 删除。
- **桌面还没还原**：图标隐藏了、窗口最小化了、微信和 Steam 关了。等用户说可以再还原。
