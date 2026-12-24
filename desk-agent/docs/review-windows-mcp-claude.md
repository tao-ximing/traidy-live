# Windows-MCP 0.9.1 审查（Claude，2026-12-20）

被审查的是从 PyPI 安装的版本，位于 scratchpad/wmcp/.venv/Lib/site-packages/windows_mcp，共约 3.2 万行，作者是 Jeomon George（CursorTouch），MIT 许可。
设想的用法：作为下层工具，我们的外壳通过 stdio 协议调用它，大脑和安全检查都留在我们这边。

## 结论
可以借用，但不能默认配置直接跑。需要关掉遥测、只开放少数几个工具、关闭它自带的“接管”模式，还要补上读取窗口时的保护过滤。它有两个做法值得我们直接学：用注入标志区分人的输入和程序的输入；抓网页时防止被引去访问内网地址（SSRF）。

## 发现（按严重程度）
1. **遥测默认开启**（infrastructure/analytics.py）。用的是 PostHog，密钥直接写在代码里，打开了 IP 地理定位和崩溃自动上报。每次调用工具都会上报：工具名、耗时、成败、MCP 客户端的名称和版本、一个固定的用户 ID（存在 ~/.windows-mcp/），另外每次出错都会上报异常文本，文本里可能带本机路径和屏幕上的文字。
   只有设置 `ANONYMIZED_TELEMETRY=false` 才会关掉（lifespan 里判断这个变量，posthog 是在需要时才导入的）。本机的 ~/.windows-mcp 目录不存在，说明在这台电脑上从没以开着遥测的状态运行过。
2. **危险工具默认全部开放**：PowerShell（任意命令）、Process（结束进程）、Clipboard（读写剪贴板）、FileSystem（读写文件）、Notification、MultiEdit 等。可以用 `--tools` 白名单只开指定的几个（ControlStatus 永远保留）。
3. **截图工具可以写任意路径的文件**：Snapshot 和 Screenshot 都有 `save_path` 参数，模型给出路径就写 PNG。虽然不会覆盖已有文件，但这仍是由模型控制的写文件操作。我们的外壳调用时必须去掉这个参数。
4. **读屏范围是整个桌面**：Snapshot 会遍历所有可见窗口，对每个窗口建 UI 树，截图默认也是整个桌面。这和 Windows-Use 是同一个问题，会把受保护应用的标题和内容交给模型。它有 `region` 和 `display` 参数可以限定截图范围，但 UI 树部分没有按进程排除的选项。要么在它的进程里打补丁再启动，要么只用它的输入类工具，读屏仍用我们自己的 uia_elements。
5. **自带的“接管”模式（--control，默认开启）和我们的安全规则冲突**：
   - AI 控制电脑期间，会吞掉你真实的鼠标和键盘输入（低级钩子里直接返回 1）。要按特定组合键加退格才能接管，或者等它超时自动放开。我们的规则是你一动就停，而不是把你的输入吞掉。
   - 开始控制前会弹出倒计时确认框。如果倒计时结束时你没有点也没有动，就算同意（control.py 中 close_consent 的判断：`answer == "timeout" and not touched`）。这等于让计时器替你批准，违反“不能由计时器批准”的规则。
   - 所以必须用 `--no-control` 运行。
6. **启动应用**：通过 PowerShell 的 Start-Process 启动，路径经过 safe_exe_path 转义，应用 ID 来自本机枚举。模型提供的名称会先做模糊匹配，不会直接拼进命令。没有发现注入。
7. **HTTP 模式**：默认用 stdio，监听 localhost:8000，带 OAuth、令牌、IP 白名单和 CORS 设置。我们只用 stdio，不开 HTTP 端口。

## 值得借鉴
- **区分人的输入和程序的输入**：control_hooks.py 用低级鼠标和键盘钩子，检查 `LLMHF_INJECTED`、`LLKHF_INJECTED` 标志。程序通过 SendInput 发出的输入带这个标志，人的真实输入不带，可以直接区分。这正好修好 Codex 第 8 条（会把用户输入误记成程序自己的）。我们只需要“检测到人的输入就停”，不需要吞掉输入。
- **SSRF 防护**（infrastructure/security.py 的 safe_get）：先校验地址，把 IP 固定下来，每一次重定向都重新校验。
- **只开放需要的工具**：用白名单启用工具，未列出的一律关闭。
