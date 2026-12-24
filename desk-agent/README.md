# desk-agent

> **已封存（2026-12-20）**：这条云端大脑路线到不了流式处理，已停止开发，但 desk-next 仍在用这里的保护名单、接管检测、测试 Edge 和面板，不能删。总结、数据和能带走的部分见 [ARCHIVE.md](ARCHIVE.md)。

用语音或文字指挥 Windows 桌面：云端大脑做决定，本地 Holo 看屏幕和定位，UIA / OCR 读准确的文字，外壳负责执行和保护。

- 结构和数据流：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- 变化和决定：[CHANGELOG.md](CHANGELOG.md)

快速开始：

```bash
./start_services.sh                      # Holo :18090 + OCR :18093
export BRAIN=gemini GEMINI_API_KEY=...   # 大脑
./loop.sh 'Open Notepad and type hello. Then close Notepad without saving.' 'notepad.exe'
```

运行时文件（会话、截图证据、语音收件箱、隔离浏览器配置）都在 `runtime/`，不进 git，其中可能有屏幕内容。
