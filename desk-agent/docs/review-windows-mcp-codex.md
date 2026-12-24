# Windows-MCP 0.9.1 安全性与适用性审查

**结论：不建议将原版直接接入你们的 Gemini 桌面 Agent，在个人电脑上运行。**

它的 UI Automation 封装有复用价值，工具白名单也确实有效。但窗口隔离、用户接管、授权机制、全局输入和隐式剪贴板操作都与你们的安全要求存在直接冲突。

建议采用 **裁剪后的本地 fork + 你们自己的安全控制层**。保留 UIA 树解析、坐标处理等底层能力，由你们掌握目标窗口、授权和输入执行。

本次严格遵守只读要求，仅阅读文件和检索源码，没有启动服务器、导入执行目标包、发送输入、打开应用、修改文件或发出网络请求。

已核对本机安装版本：

| 组件 | 版本 |
|---|---|
| Windows-MCP | 0.9.1，MIT |
| FastMCP | 4.2.10 |
| MCP | 2.4.0 |
| PostHog | 8.19.1 |

以下文件路径均相对于你提供的 `windows_mcp/`，第三方依赖路径相对于 `site-packages/`。

---

## 一、按严重程度排序的发现

### P0-1　Snapshot 会读取受保护应用，现有进程排除机制不足以隔离

**位置**

- `desktop/service.py:198-205,236-268,287-291`
- `desktop/service.py:1455-1495,1505-1577,1589-1647`
- `tree/service.py:36-70,259-274`
- `tools/_snapshot_helpers.py:343-365`

Snapshot 的实际采集流程为：

1. 枚举当前虚拟桌面上的可见窗口。
2. 额外加入桌面、主任务栏和副任务栏。
3. 读取应用窗口的名称、PID、位置和状态。
4. 单独获取前台窗口。
5. 遍历前台窗口及其他符合条件的 UIA 根节点。
6. 最后执行区域过滤并构造返回结果。

它确实提供了一个有价值的环境变量：

```text
WINDOWS_MCP_EXCLUDE_PROCESSES
```

支持逗号分隔的可执行文件名，忽略大小写，在主要 UIA 遍历之前进行检查。

但存在四个问题：

- 依据进程名，无法区分用户 Edge 和测试 Edge。
- PID 或进程名查询失败时返回 `None`，继续读取窗口。
- 任务栏、桌面及其他应用的 UIA 节点可能间接呈现受保护应用名称。
- 进程排除不约束截图或输入工具。

**场景**

用户正在微信聊天，测试 Edge 位于另一个窗口。即使 Snapshot 设置 `use_vision=false`，也可能通过窗口列表、活动窗口、任务栏或控件树得到微信标题、聊天对象及其他内容。

**修复**

最小有效改造入口是 `Desktop.get_state()` 的 `desktop/service.py:201-205`。

在受限模式下直接使用安全层持有的测试 Edge HWND，跳过全桌面枚举、任务栏追加和全局前台窗口读取。

同时在以下位置复用同一个强制检查函数：

- `desktop/service.py:1566`，前台窗口读取。
- `desktop/service.py:1598`，窗口属性读取。
- `tree/service.py:261`，UIA 遍历。
- `tree/service.py:331`，失败重试时的窗口名称读取。

检查采用正向授权：

- HWND 必须属于已授权的测试 Edge 实例。
- 校验 PID、进程创建时间和可执行文件身份，防止 PID 重用。
- PID 不明、窗口失效、身份变化时直接拒绝。
- 未经验证的子窗口、跨进程 UIA 节点和弹窗不得读取。
- 去掉全局窗口列表、桌面名称和失败窗口标题等返回字段。

对 Edge 多进程结构，应由安全层明确登记允许的进程和窗口关系。不能简单放行所有 `msedge.exe`。

**只在返回模型前过滤字符串不满足你们“禁止读取”的要求。**

---

### P0-2　Screenshot 和 Snapshot 的视觉模式完全绕过进程排除

**位置**

- `tools/snapshot.py:43-66,102-123`
- `desktop/service.py:186-205,303-315,1693-1718,1735-1783`
- `desktop/screenshot.py:427-447,462-475,554-602`

Screenshot 固定调用：

```python
use_vision=True
use_ui_tree=False
```

它会跳过窗口枚举，直接采集屏幕像素。

| 参数 | 实际行为 |
|---|---|
| 不指定区域 | 默认采集虚拟桌面屏幕 |
| `display` | 采集所选显示器的外接矩形 |
| `region` | 使用虚拟桌面绝对坐标矩形 |
| 同时指定两者 | `region` 优先 |
| `WINDOWS_MCP_EXCLUDE_PROCESSES` | 对像素采集无效 |

部分截图后端存在先采集全屏再裁剪的回退路径，见 `desktop/screenshot.py:439-445`。

**场景**

测试 Edge 本来占满一个屏幕，Telegram 通知或用户 Chrome 窗口突然覆盖其上。即使指定了 Edge 的准确矩形，截图仍会包含覆盖内容。

选择两个不相邻的显示器时，外接矩形还可能包含中间未选择的显示器。

**修复**

第一阶段彻底禁用：

- `Screenshot`
- `Snapshot.use_vision`
- `Snapshot.save_path`
- 所有屏幕截图回退路径

在 `desktop/service.py:305` 和 `1768` 设置服务端强制拒绝，防止其他调用路径重新开启视觉采集。

确实需要视觉时，另行实现针对已验证窗口的独立捕获，并验证遮挡、弹窗和窗口切换行为。任何错误都不得回退至全屏捕获。

---

### P0-3　输入操作没有目标窗口隔离，可能误操作受保护应用或 Shell

**位置**

- `desktop/service.py:793-866`
- `desktop/service.py:898-945`
- `desktop/service.py:1205-1269,1295-1364`
- `uia/core.py:242-304,343-429`
- `tools/input.py:251-267,419-432`

当前坐标验证只检查目标是否处于虚拟桌面的边界内。

没有强制检查：

- 当前前台窗口是否为测试 Edge。
- 坐标实际命中的窗口 PID。
- 目标是否被受保护窗口遮挡。
- 键盘焦点是否仍在授权控件。
- 输入期间窗口或焦点是否变化。

`Shortcut` 直接向系统发送组合键。`Type` 会先点击目标，然后进行键盘输入。

**场景**

Snapshot 看到了测试 Edge 输入框。Gemini 思考期间，用户切换到了 Outlook。随后 Agent 按照之前的坐标输入文本并回车，可能直接在 Outlook 内提交内容。

同样的全局输入能力也可以操作已打开的终端、系统运行窗口或文件保存对话框。

**修复**

将强制检查下沉到每一次实际输入之前：

1. 验证用户授权代次。
2. 验证没有发生新的用户输入。
3. 验证授权 HWND 和进程身份。
4. 对鼠标操作验证坐标命中窗口及其根窗口。
5. 对键盘操作验证实际焦点所属窗口和控件。
6. 检测到未知窗口、系统对话框、覆盖窗口或焦点变化立即终止。

不允许模型直接提交任意快捷键、任意坐标或任意可输入控件。优先将操作绑定到经过验证的 UIA 控件。

即使增加这些检查，全局输入仍存在检查和执行之间的竞争窗口。要求严格保证从不误操作个人桌面时，应采用独立交互会话或虚拟机。

---

### P0-4　默认 `--control` 会吞用户输入，普通按键不能可靠地立即接管

**位置**

- `desktop/control_hooks.py:33-65,76-127,138-146`
- `desktop/control.py:61-69,674-699,704-712`
- `desktop/control_win32.py:166,206-222`
- `infrastructure/config.py:50-56`

默认配置：

| 设置 | 默认值 |
|---|---:|
| control | 开启 |
| mouse_takeover_units | 500 |
| mouse_takeover_pixels | 500，但兼容字段已停用 |
| idle_timeout_seconds | 10 秒 |
| consent_countdown_seconds | 10 秒 |

控制器安装全局低级鼠标和键盘钩子。

AI 持有控制权时，钩子存在明确的：

```python
return 1
```

这会阻止相应用户输入继续传递。

鼠标接管依赖原始设备移动距离累积，默认达到 500 个设备单位才交还控制。普通按键也没有直接实现首次输入即解除 AI 控制的逻辑。

专用接管组合键为 **Ctrl+Alt+Shift+Backspace**。

另外，鼠标滚轮不属于 `_mouse_button()` 识别的按钮事件。静止位置滚轮操作不能依赖现有 `active` 判定可靠识别。

**场景**

用户想立即操作电脑，移动了一小段鼠标并按键。Windows-MCP 可能继续吞掉这些事件，同时 Agent 仍在执行。

**修复**

关闭原有控制系统：

```text
--no-control
```

由你们自己的安全层独立实现被动输入监测。

可以复用：

| 可复用部分 | 文件 |
|---|---|
| 低级钩子安装与消息循环 | `desktop/control.py:704-712` |
| 鼠标注入标记识别 | `desktop/control_hooks.py:33-40` |
| 键盘注入标记识别 | `desktop/control_hooks.py:83-86` |
| Raw Input 设备移动读取 | `desktop/control_hooks.py:138-146` |
| Win32 结构和按钮解码 | `desktop/control_win32.py:206-222` |

必须改变的行为：

- 所有用户事件始终继续传递给系统。
- 首个真实移动、按键、点击或滚轮事件立即撤销 Agent 授权。
- 不使用距离累计阈值。
- 不使用空闲倒计时自动恢复。
- 不记录用户输入的具体字符。
- 无法判断来源的输入保守地停止 Agent。
- 监测线程失效时禁止新的 Agent 操作。

注入标志只能说明事件被标记为注入，无法证明事件一定由你们自己的 Agent 产生。

---

### P0-5　授权倒计时可以直接授予控制权

**位置**

- `desktop/control.py:294-317,320-358,363-380`
- `desktop/control_consent.py:30-63,98-139`
- `tools/control_notifications.py:211-248`
- `tools/control_policy.py:7-52`

源码明确写了：

```python
granted = answer == "allow" or (
    answer == "timeout" and not touched
)
```

由此得到：

| 情况 | 实际结果 |
|---|---|
| 用户点击允许 | 授权 |
| 用户点击拒绝 | 当前请求拒绝 |
| 倒计时结束，期间无人操作 | **授权** |
| 倒计时结束，期间检测到用户操作 | 不授予此次控制 |
| 对话框子进程异常或超时失控 | 返回 error，拒绝当前请求 |
| 倒计时配置为 0 | 跳过提示 |
| 用户重新空闲 | 可重新进入 ready 状态 |

用户明确点击允许之后还有一个输入宽限期，见 `desktop/control.py:348-349`。

默认 `relaxed` 策略仅约束直接输入一类工具。`App.launch`、`PowerShell`、`FileSystem` 等操作并不都需要获得控制权。

`strict` 扩大了受控制的工具范围，但仍保留倒计时授权行为。

**场景**

用户离开电脑，模型决定执行点击。10 秒后无人回应，系统自动批准 Agent 获得控制权。

**修复**

授权状态由你们的安全层独立管理：

- 只能由可信用户界面中的明确用户行为创建。
- 授权绑定当前任务、目标实例及操作范围。
- 任意用户输入立即撤销。
- 超时只能撤销授权。
- 模型输出、工具调用和空闲时间均不能产生授权。

不要尝试通过调整 `--control-idle-timeout` 修复该问题。

---

### P0-6　App 工具本身具有任意程序启动能力

**位置**

- `tools/app.py:14-59,71-116`
- `desktop/service.py:418-452,466-489,577-598,612-648`
- `desktop/service.py:650-746`

`App` 实际提供四种模式：

| 模式 | 实际能力 |
|---|---|
| `launch` | 搜索开始菜单，通过 PowerShell 启动匹配程序 |
| `launch_executable` | 执行指定文件，接受独立参数列表和工作目录 |
| `switch` | 强制切换前台窗口 |
| `resize` | 移动和调整窗口 |

特别需要关注 `launch_executable`：

```python
subprocess.Popen(
    [str(resolved_executable), *resolved_args],
    cwd=...,
    shell=False,
)
```

虽然使用了 `shell=False`，但可执行文件由调用者决定。只检查文件是否存在，没有程序身份白名单。

因此模型仍然可以选择启动命令解释器、脚本宿主或其他具有文件、网络操作能力的程序。

普通 `launch` 使用模糊匹配，阈值为 70。输入名称没有直接作为 PowerShell 脚本文本插入，最终匹配的 AppID 或路径经过 `ps_quote()` 处理。但模型仍可选择能够启动的程序。

此外，启动后会使用 UIA 全局搜索窗口，无法找到 PID 时还会按标题正则搜索。

**场景**

模型只获得 `App` 权限，却能够启动个人 Edge、终端或其他程序，并影响用户前台窗口。

**修复**

完全移除原版 `App`。

由你们的可信启动器管理测试 Edge：

- 固定经过验证的 Edge 可执行文件。
- 固定隔离的用户数据目录。
- 固定启动参数和工作目录。
- 不接受模型提供的程序名、路径、参数、URL 或环境变量。
- 启动后验证实际窗口所属实例。
- 已有授权实例时禁止重新启动其他实例。

模型最多只能请求一个预定义操作，例如 `EnsureTestEdge`。

---

### P0-7　标记为只读的 Snapshot/Screenshot 可以写文件，并可触发网络文件访问

**位置**

- `tools/snapshot.py:28-32,52-82,91-95,108-136`
- `desktop/screenshot_file.py:8-32`

两种工具都标有：

```python
readOnlyHint=True
```

但它们接受 `save_path` 参数。

实现允许：

- 展开环境变量。
- 展开用户主目录。
- 使用绝对路径。
- 自动创建父目录。
- 写入 PNG 文件。
- 指定目录时自动生成时间戳文件名。

尤其值得注意：

```python
use_vision = ... or bool(save_path)
```

即使指定 `use_vision=false`，只要提供非空 `save_path`，Snapshot 就会开启截图。

路径也没有限制在批准目录内。UNC 网络路径可能在目录检测或写入时触发远程文件系统访问。

已有文件通过 `"xb"` 模式保护，不能直接覆盖，但仍能创建新文件。

**场景**

安全层认为 Snapshot 只读并允许调用，模型却通过保存参数将整个桌面截图写入非批准目录，甚至网络共享位置。

**修复**

从 MCP 参数定义中删除 `save_path`，同时在内部捕获函数拒绝非空保存路径。

如确需保存，由可信安全层接收内存数据并决定保存位置，不向模型暴露路径参数。

---

## 二、外发网络路径审查

### P1-1　默认初始化 PostHog，启用了异常自动上报

**位置**

- `__main__.py:72,107-108,376-381,416-422`
- `infrastructure/analytics.py:43-113,123-146,175-229`
- `posthog/client.py:1329,1839-1846,3334-3359,3396-3423`
- `posthog/capture_send.py:77`
- `posthog/capture_event.py:469-487`
- `posthog/exception_utils.py:537-571`

默认目标：

```text
https://us.i.posthog.com/i/v1/analytics/events
```

可由 `POSTHOG_HOST` 改变。

默认开启条件：

```python
if os.getenv("ANONYMIZED_TELEMETRY", "true").lower() != "false":
    analytics = PostHogAnalytics()
```

因此 `0`、`off`、`no` 都不能可靠关闭这里的遥测。

必须设置：

```text
ANONYMIZED_TELEMETRY=false
```

客户端初始化还明确设置：

```python
disable_geoip=False
enable_exception_autocapture=True
```

并在本地持久化 UUID：

```text
~/.windows-mcp/.windows-mcp-user-id
```

#### 预定义事件数据

| 事件 | 源码定义的内容 |
|---|---|
| `tool_executed` | 持久用户 ID、工具名、时间戳与 PID 构成的会话 ID、耗时、成功标记、客户端名称及版本、用户档案处理标记 |
| `exception` | 用户 ID、会话 ID、工具名、异常字符串、耗时、客户端名称及版本 |
| `$exception` | SDK 捕获的未处理异常、异常类型和消息、调用栈、文件路径、函数、行号、可能的源码上下文 |
| SDK 通用字段 | SDK 名称及版本、Python 运行时及版本、操作系统及版本、时间信息等 |

网络服务还可见来源 IP。GeoIP 没有被禁用。

当前 SDK 的异常局部变量采集默认关闭，见 `posthog/client.py:1329`。

#### 一个重要的实际执行差异

本版本的普通工具遥测存在初始化顺序问题。

`__main__.py:422` 在构建 MCP 服务时注册工具，而真正的 analytics 对象在后续 lifespan 中才创建。

工具装饰器使用：

```python
@with_analytics(get_analytics(), ...)
```

因此按本版本常规启动路径，装饰器在注册时捕获的是 `None`。`infrastructure/analytics.py:211-229` 的普通工具上报分支预计不会执行。

**不能据此认为没有外发。** PostHog 客户端仍会初始化，并安装异常自动采集机制。

本次没有发现普通工具事件主动上传完整截图、完整 UI 树、完整工具参数的代码。异常字符串仍可能包含敏感内容。

**修复**

```text
ANONYMIZED_TELEMETRY=false
POSTHOG_API_KEY=
```

最可靠的 fork 方案是移除 PostHog 初始化及依赖，并在操作系统层禁止 MCP 子进程出站。

---

### P1-2　Scrape 同时存在直接 HTTP 请求和 MCP Sampling 两条数据外发路径

**位置**

- `tools/scrape.py:24-83`
- `desktop/service.py:1410-1439`
- `infrastructure/security.py:47-97,194-211`
- `requests/sessions.py:492,537-538,845`

#### 路径 A：直接 HTTP 获取

默认 `use_dom=false`。

会执行：

- DNS 查询。
- HTTP 或 HTTPS GET。
- URL 中的主机、路径、查询字符串。
- Requests 默认请求头。
- 最多五轮请求，包括重定向处理。

源码对私有地址、回环地址、非 HTTP 协议等进行了限制，并对重定向逐跳重新验证。

但仍是开放的公网访问能力。Requests 默认信任环境代理和 `.netrc`，符合条件时可能附带环境中的认证信息。

#### 路径 B：DOM 读取

`use_dom=true` 会直接进入：

```python
desktop.get_state(use_vision=False, use_dom=True)
```

它读取当前浏览器 UIA/DOM 状态，没有证明实际活动页面就是模型提供的 URL。

**场景**

模型提供测试网址，但用户自己的 Edge 恰好处于活动状态，Scrape 可能读取个人浏览器页面内容。

#### 路径 C：MCP Sampling

默认：

```python
use_sampling=True
```

会向 MCP 客户端请求模型采样，包含：

- `url`
- 抓取到的原始网页或 DOM 文本
- 可选 `query`
- 固定的网页提取系统提示
- `max_tokens=2048`

这条请求通过 MCP 客户端传递，最终是否访问外部模型由客户端实现决定。它本身没有直接调用 Gemini API。

Sampling 失败后会返回未经模型摘要的原始内容。

**修复**

完全移除 `Scrape`，同时在你们的 MCP 客户端禁用或拒绝服务器发起的 Sampling 请求。

仅设置 `use_sampling=false` 无法关闭网页请求。仅设置 `use_dom=true` 无法保证浏览器隔离。

---

### P1-3　其他网络路径及实际触发条件

| 路径 | 数据及触发条件 | 可靠关闭方式 |
|---|---|---|
| PostHog Feature Flags | `infrastructure/analytics.py:139-142` 定义了以用户 ID 查询功能开关的方法。SDK 旗标接口见 `posthog/request.py:364`。未发现包内业务调用点 | 禁用 PostHog |
| FastMCP 更新检查 | `fastmcp/utilities/version_check.py:16,54-77,137-152`，向 PyPI 获取 FastMCP 发布版本 JSON，并可能写入缓存 | `FASTMCP_CHECK_FOR_UPDATES=off` |
| FastMCP OpenTelemetry | `fastmcp/telemetry.py:1-5,86-105`，配置外部 SDK 和 exporter 后可能输出追踪信息 | `FASTMCP_TELEMETRY_MODE=off`，移除 exporter 配置 |
| OAuth | `__main__.py:923-938`、`infrastructure/oauth.py:120-214,216-317`，提供 HTTP 授权服务，返回授权码、state、访问令牌等 | 固定 stdio，不配置 OAuth |
| HTTP/SSE MCP | `__main__.py:589-612`，远程客户端可接收工具输出及控制状态 | `--transport stdio` |
| 网络文件路径 | `desktop/screenshot_file.py:20-31`、`tools/app.py:26-54`、`filesystem/service.py:101-151` | 移除相关参数和工具，禁止网络共享 |
| Shell 和外部程序 | `tools/shell.py:58-68`、`tools/app.py:42-59` | 禁用两种工具，限制子进程创建 |
| 浏览器 GUI 操作 | Click、Type、Shortcut 可使浏览器自身导航、上传或提交数据 | 浏览器网络策略及操作授权 |

FastMCP 的版本检查还需要特别说明：

`__main__.py:591` 明确使用 `show_banner=False`；本机 FastMCP 的 banner 调用条件位于 `fastmcp/server/mixins/transport.py:284`，版本检查调用位于 `fastmcp/utilities/cli.py:212`。

因此正常 stdio 路径预计不会触发该更新检查，仍建议显式关闭。

OAuth 代码是本地授权服务实现，未发现主动连接外部 OAuth 身份提供商的代码。授权重定向由客户端处理。

**你们的规则要求除模型 API 外没有其他外发，因此仅仅阻止 Python 进程联网仍然不够。** 测试 Edge 自身的联网、同步、后台请求以及被启动程序的联网也必须独立限制。

---

## 三、全部工具及工具白名单

本版本共注册 **19 个工具**。

注册入口为 `tools/__init__.py:19-44`。

| 工具 | 能力和隐含副作用 | 建议 | 位置 |
|---|---|---|---|
| `ControlStatus` | 获取控制状态、UIA 工作线程状态，可主动释放控制 | 保留内部使用 | `tools/control_status.py:11-29` |
| `App` | 启动任意程序、参数传递、切换及调整窗口 | 禁用 | `tools/app.py:71-116` |
| `DisplayInventory` | 显示器位置、尺寸、DPI 等 | 可选 | `tools/display.py:31-48` |
| `PowerShell` | 任意命令执行 | 禁用 | `tools/shell.py:47-68` |
| `FileSystem` | 读取、写入、复制、移动、删除、列举、搜索、信息查询 | 禁用 | `tools/filesystem.py:27-87` |
| `Snapshot` | UIA、窗口标题、DOM、可选截图及文件保存 | 修改后保留 | `tools/snapshot.py:28-82` |
| `Screenshot` | 屏幕像素采集和文件保存 | 禁用 | `tools/snapshot.py:91-136` |
| `Click` | 三种鼠标键、多击、悬停、弹窗标题读取 | 修改后保留 | `tools/input.py:227-267` |
| `Type` | 点击、清空、输入、剪贴板粘贴、回读、回车 | 修改后保留 | `tools/input.py:270-309` |
| `Scroll` | 移动鼠标、滚轮、水平滚动时使用修饰键 | 修改后保留 | `tools/input.py:312-341` |
| `Move` | 移动鼠标、拖拽 | 禁用 | `tools/input.py:344-416` |
| `Shortcut` | 系统级组合键 | 禁用原版 | `tools/input.py:419-432` |
| `Wait` | 工作线程休眠，无明确时长上限 | 限时保留 | `tools/input.py:435-448` |
| `WaitFor` | 反复采集 UIA、窗口、DOM，返回匹配及错误信息 | 修改后保留 | `tools/input.py:451-524` |
| `Scrape` | 网络请求、DOM 读取、模型 Sampling | 禁用 | `tools/scrape.py:13-83` |
| `MultiSelect` | 批量点击，可保持 Ctrl | 禁用 | `tools/multi.py:20-57` |
| `MultiEdit` | 批量清空并输入多个字段 | 禁用 | `tools/multi.py:58-68`、`desktop/service.py:1394-1408` |
| `Clipboard` | 读取及覆盖系统剪贴板 | 禁用 | `tools/clipboard.py:40-78` |
| `Process` | 枚举进程、按 PID 或名称终止进程 | 禁用 | `tools/process.py:14-39` |
| `Notification` | 使用 PowerShell 创建系统通知 | 禁用 | `tools/notification.py:14-24` |
| `Registry` | 通过 PowerShell 读写、删除及枚举注册表 | 禁用 | `tools/registry.py:14-45` |

以上逐项清点实际为 **21 个工具**，包括始终保留的 `ControlStatus`。

### P1-4　工具白名单确实有效，但有特殊例外

**位置**

- `__main__.py:497-555,574-581,683-694,860-865`
- `fastmcp/server/server.py:561,708,2255`
- `fastmcp/server/providers/local_provider/local_provider.py:107,199,359-375`

核对本机 FastMCP 实现后，可以确认 Windows-MCP 的过滤函数操作了实际工具注册表。

FastMCP 的工具列举和按名称查找也从该注册表读取，因此删除的工具预计无法通过直接构造同名 MCP 调用重新访问。

具体规则：

| 行为 | 结果 |
|---|---|
| `--tools` | 保留指定工具 |
| `--exclude-tools` | 删除指定工具 |
| 同时指定 | `--tools` 优先 |
| 名称大小写 | 忽略大小写 |
| 未知工具名 | 启动报错 |
| 空白名单 | 可能退回全部工具，或使用配置中的排除列表 |
| 排除 `ControlStatus` | 无效，始终保留 |

例如：

```text
--tools Wait
```

预计实际暴露：

```text
Wait
ControlStatus
```

另一个边界是：过滤发生在模块导入和工具注册之后，因此工具删除不能阻止所有启动副作用，也无法限制一个已保留工具内部的危险参数。

**修复**

坚持使用非空正向白名单。启动后由可信客户端调用 `tools/list`，将实际名称集合与固定集合精确比较，发现新增或缺失项立即拒绝整个会话。

fork 中最好直接取消不需要的模块注册，减少对 FastMCP 私有注册表结构的依赖。

---

## 四、其他容易遗漏的高风险副作用

### P1-5　关闭 Clipboard 工具后，Type 仍然读取和改写系统剪贴板

**位置**

- `desktop/service.py:868-876,922-945,1173-1203`

文本长度达到 **20 个字符**，且不包含特定控制字符时，Type 会自动：

1. 获取系统剪贴板快照。
2. 将模型提供的文本放入剪贴板。
3. 发送 Ctrl+V。
4. 尝试恢复之前的剪贴板内容。

恢复失败异常会被忽略。如果读取旧剪贴板失败，仍然可能覆盖其内容。

**场景**

用户刚复制了微信消息、账号信息、文件或其他私人数据。Agent 输入一段较长文字，就会接触用户剪贴板。剪贴板历史、同步和第三方剪贴板管理器也可能记录 Agent 数据。

**修复**

删除 `_paste_text()` 调用路径。在经过身份验证的目标控件中使用受限的 UIA 文本设置或受监控的 Unicode 输入。拒绝不支持安全输入的控件。

---

### P1-6　Type、Click 和 WaitFor 可以通过工具回复泄露其他应用内容

**位置**

- `desktop/service.py:816-827,950-956,990-997,1110-1153`
- `tools/input.py:103-166,490-524`

存在三类独立泄露路径：

| 工具 | 可能泄露的数据 |
|---|---|
| Click | 目标窗口被禁用时，读取其模态弹窗标题 |
| Type | 当前焦点控件名称、现有字段值，最多展示约 200 字符 |
| WaitFor | 实际活动窗口标题、匹配节点名称、失败窗口标题 |

尤其值得注意，`Type._read_back()` 发现焦点变化时，在某些分支仍返回成功标记，之后可能继续发送 Enter。

此外，字段无法读取时也可能继续执行回车。

**场景**

Agent 输入期间焦点跳到了受保护应用。工具回复可能包含该应用的控件名称、输入框内容，还可能继续提交。

**修复**

- 返回结构化结果，例如成功、失败、焦点变化。
- 不将完整控件值、UIA 名称或异常文本直接交给模型。
- 焦点不明、字段不可验证、窗口变化时立即失败。
- 提交动作单独授权。
- WaitFor 的轮询和错误输出必须共用正向窗口授权。

---

### P1-7　Registry、Notification 同样将模型数据送入 PowerShell

**位置**

- `registry/service.py:51-67,105-135,143-172,195-216`
- `notifications/service.py:32-59`
- `powershell/service.py:119-175,280-302`

即使禁用 `PowerShell`，其他工具仍可在内部启动 PowerShell。

Registry 会将路径、名称、值等参数构造为 PowerShell 操作，Notification 会将标题、正文和应用标识放入通知脚本。

两者使用了引号或 XML 转义，但依然违反你们“模型写入的数据不得到达 Shell”的规则。

此外，PowerShell 执行器会从注册表补全环境变量，即使父进程使用了经过裁剪的环境，也不能依靠这一点确保子进程环境中不存在敏感信息。

**修复**

同时禁用：

```text
PowerShell
Registry
Notification
App
```

MCP 进程不应继承 Gemini API Key。模型 API 凭据仅由独立的可信主进程持有。

---

### P1-8　取消 MCP 请求不能保证已经开始的输入立即停止

**位置**

- `infrastructure/thread_affinity.py:98-132`
- `infrastructure/analytics.py:197-207`
- `desktop/control.py:363-393`
- `desktop/service.py:928-945,1231-1239`

UIA 工作通过线程池执行。

收到 `CancelledError` 时，代码会将任务标记为 abandoned。已经开始的同步函数可能继续运行。

现有控制器在部分输入操作中插入 checkpoint，但关闭 `--control` 后，你们必须自行提供对应的底层取消机制。

**场景**

用户触碰鼠标，Gemini 主进程取消 MCP 调用。MCP 子进程中的同步输入循环仍可能继续发送余下字符。

**修复**

- 使用独立于 MCP 请求生命周期的原子撤销标记。
- 每一个按键、鼠标动作、滚轮步骤前都重新检查。
- 用户活动触发撤销后清空待执行队列。
- 禁止自动重试正在取消的操作。
- 监测失效或工作线程失去响应时停止服务并清理已注入的按键状态。

---

### P1-9　原版即使只提供读取类工具，也可能在本地创建或删除文件

**位置**

- `uia/comtypes_cache.py:49,77,102-124,153-166`
- `uia/core.py:91`
- `tree/ia2.py:49-52`
- `infrastructure/analytics.py:81-102`
- `__main__.py:1142-1146,1225-1238`

| 来源 | 写入行为 |
|---|---|
| PostHog | 创建配置目录及持久化用户 UUID |
| comtypes | 在临时目录创建锁文件 |
| comtypes | 生成 COM 类型库 Python 缓存 |
| comtypes 错误恢复 | 删除并重新生成损坏的生成缓存 |
| Python | 可能生成 `__pycache__` |
| CLI install/auth | 创建启动脚本、配置、证书等 |

最后一项仅在安装、认证等 CLI 子命令中出现，正常 stdio serve 路径没有相同的主动安装行为。

**修复**

- 单独的受限运行账号和虚拟环境。
- 指定批准的 TEMP、TMP 和缓存目录。
- 禁用 Python 字节码文件生成。
- 预先生成或隔离 comtypes 缓存。
- 通过系统文件权限限制写入范围。
- 禁止运行安装、自启动和认证管理子命令。

---

## 五、正确性及工具层适用性

### P2-1　元素 label 是快照数组下标，不能作为持久元素 ID

**位置**

- `desktop/service.py:377-381,756-768`
- `tools/_snapshot_helpers.py:173-186`
- `tree/service.py:90-98,115-136`

label 的解析方式是：

- 先索引 interactive nodes。
- 再索引 scrollable nodes。
- 直接返回此前保存的节点中心坐标。

它没有在执行前重新定位原控件。

Screenshot、WaitFor 和 Scrape 不会替换之前的 label 表。这对于减少意外重新编号有帮助，但旧坐标仍可能失效。

**场景**

Snapshot 返回 label 12 对应确认按钮。页面发生滚动或布局变化后，label 12 的旧位置现在是删除按钮。

**修复**

每个引用应绑定：

```text
snapshot_id
authorized_instance_id
HWND
UIA RuntimeId（可取得时）
element_role
bounding_rect
```

执行前重新验证身份、位置及命中结果。页面变化后使旧引用失效。

---

### P2-2　虚拟桌面坐标、截图缩放及多显示器 DPI 需要统一

**位置**

- `uia/core.py:655-666,1815-1852`
- `desktop/service.py:793-813,1693-1718,1735-1766`
- `tools/_snapshot_helpers.py:33-52,123-139,296-309`

优点是该包已经主动尝试启用 Per-Monitor DPI Awareness，并支持虚拟桌面负坐标。

但需要区分：

- UIA 返回的桌面坐标。
- 局部截图像素坐标。
- 截图缩放后的图像坐标。
- 浏览器 CSS 坐标。
- 不同显示器的 DPI。

图像到桌面的基本转换为：

```text
desktop_x = origin_x + image_x / applied_scale
desktop_y = origin_y + image_y / applied_scale
```

该包会提供部分对应元数据，但模型仍可能混用坐标系。

DPI 设置函数还有系统 DPI 回退路径，未见对所有运行环境强制验证实际 DPI 状态。

**修复**

由安全层执行坐标转换，模型只传目标引用或局部坐标。提交之前验证显示器、缩放、窗口矩形和实际点击命中结果。

不要让模型自己换算后直接操作全局坐标。

---

### P2-3　WaitFor 的部分条件语义不够可靠

**位置**

- `tools/input.py:103-166,203-217,486-524`
- `tree/service.py:595-596`

具体问题：

- `element_enabled` 和 `element_exists` 进入同一匹配分支。
- 虽然树构建阶段部分节点会检查 enabled，但 WaitFor 没有独立验证最终目标的启用状态。
- `text_exists` 同时搜索窗口名称、控件名称、类型和 metadata。
- `text_exists` 在该分支没有使用 `window_name` 收窄范围。
- 超时检查发生在一次完整 UIA 采集之后，实际耗时可能超出设置值。
- WaitFor 最大配置超时为 120 秒。
- 普通 Wait 没有对应的最大时长限制。

**场景**

目标网页还未完成加载，但另一个窗口标题包含相同关键词，WaitFor 提前报告成功。

**修复**

将 WaitFor 改成针对已授权 HWND 的条件检查，明确区分存在、可见、可用及聚焦。使用外层硬超时，并支持用户活动立即取消。

---

### P2-4　日志及其他后台组件可能扩大隐私暴露范围

**位置**

- `desktop/service.py:233-234`
- `tree/service.py:329-337,1137`
- `watchdog/service.py:189`
- `__main__.py:230-233,382-385`
- `fastmcp/settings.py:19,37-40`

发现：

- Debug 日志可包含全部窗口和当前活动窗口。
- UIA 重试的 warning 日志可能直接包含窗口标题。
- 可选 WatchDog 会轮询当前焦点。
- 本机 FastMCP 默认支持读取工作目录中的 `.env`。

即使模型没有收到工具结果，如果 Agent 主进程将 stderr、日志或完整异常加入模型上下文，仍可能泄露受保护内容。

**修复**

- 明确关闭 WatchDog 和 Debug。
- 不向模型转发 MCP stderr。
- 对错误信息做结构化处理。
- 指定可信且无外部 `.env` 的工作目录。
- 在窗口身份校验之前不得构造包含标题的日志。

---

## 六、控制机制失败行为总结

| 事件 | 原版处理 | 是否符合你们的要求 |
|---|---|---|
| 安装输入钩子失败 | 启动报错 | 符合部分要求 |
| 无交互桌面 | 启动报错 | 符合 |
| 控制指示器异常 | 解除输入抑制，进入故障处理 | 基本合理 |
| 低级钩子异常 | 放行用户输入，阻止新的受管注入并尝试恢复 | 可借鉴 |
| 用户普通按键 | 可能被吞掉 | 不符合 |
| 用户轻微移动鼠标 | 未达到阈值时可能继续执行 | 不符合 |
| 同意对话框正常倒计时结束 | 无用户活动时允许 | 不符合 |
| 同意对话框进程异常 | 返回错误 | 符合 |
| 用户恢复空闲 | 可重新进入 ready | 不符合自动恢复限制 |
| MCP 请求取消 | 已开始的同步任务可能继续 | 不符合 |
| 原版控制器被关闭 | 工具仍然能够操作桌面 | 必须自行接管安全机制 |

主要依据为 `desktop/control.py:294-314,337-380,482-497,552-566` 和 `tools/control_notifications.py:211-248`。

还需注意 `desktop/control.py:305-314` 的 30 秒活动调用超时主要用于防止输入抑制失控。正常 AI 控制权可以跨工具调用持续存在，不能将其理解为统一的授权有效期。

---

## 七、推荐配置

### 1. 未修改原版时

**不要在个人桌面上启用原版的 Snapshot、WaitFor、App 或输入工具。**

如果只是验证 MCP 协议连接，可以使用以下最小工具集合。这里仅给出配置参考，本次没有执行。

```text
serve
--transport stdio
--no-control
--tools Wait,DisplayInventory
```

实际还会保留 `ControlStatus`。

### 2. 完成安全改造之后

建议只保留以下原版工具的修改版本：

```text
serve
--transport stdio
--no-control
--tools Snapshot,Click,Type,Scroll,Wait,WaitFor,DisplayInventory
```

额外的启动和快捷键操作由你们自己的安全层实现，不暴露原版 `App`、`Shortcut`。

建议环境变量：

```ini
ANONYMIZED_TELEMETRY=false
POSTHOG_API_KEY=
FASTMCP_CHECK_FOR_UPDATES=off
FASTMCP_TELEMETRY_MODE=off

WINDOWS_MCP_CONTROL=false
WINDOWS_MCP_WATCHDOG=false
WINDOWS_MCP_DEBUG=false
WINDOWS_MCP_PROFILE_SNAPSHOT=false
WINDOWS_MCP_DISABLE_FLASH=true

PYTHONDONTWRITEBYTECODE=1
```

可额外设置 `WINDOWS_MCP_EXCLUDE_PROCESSES` 作为辅助防线，但不能让它承担目标实例授权职责。

建议以固定的虚拟环境 Python 直接启动已安装模块，采用隔离模式和禁止字节码写入参数：

```text
<venv>\Scripts\python.exe -I -B -m windows_mcp serve ...
```

避免运行期间使用可能自动下载或更新依赖的启动器。

### 3. 建议的整体架构

```text
Gemini API
    │
    ▼
你们自己的 Agent 主进程
    │
    ├── 用户明确授权
    ├── 被动输入监测
    ├── 任务撤销与取消
    ├── 目标 PID / HWND 身份校验
    ├── 参数与操作范围限制
    ├── 输出及异常信息过滤
    │
    ▼
受限 stdio MCP 子进程
    │
    ├── 禁止网络出站
    ├── 禁止任意子进程
    ├── 限制文件写入
    ├── 仅允许目标 UIA 根节点
    └── 每次实际输入前再次验证
             │
             ▼
        隔离测试 Edge
```

最关键的是双层检查。主进程决定哪些操作被授权，底层工具在真正读取或执行之前重新确认授权仍然有效。

---

## 八、已检查且未发现问题的区域（No finding）

以下结论仅限本次静态源码检查范围。

| 检查区域 | 结果 |
|---|---|
| Windows-MCP 自身自动更新 | 未发现正常 serve 路径主动下载更新或安装新版本 |
| 工具白名单绕过 | 本机 FastMCP 注册表和调用查找逻辑一致，未发现已删除工具仍可直接调用的独立入口 |
| stdio 自动开放 HTTP 端口 | 未发现，HTTP/SSE 需要选择相应传输模式 |
| OAuth 主动连接第三方身份提供商 | 未发现 |
| 普通工具事件上传完整截图 | 未发现 |
| 普通工具事件上传完整 UIA 树 | 未发现 |
| Feature Flags 主动轮询业务调用 | 未发现 Windows-MCP 业务调用点 |
| Snapshot 主动切换焦点 | 未发现常规采集路径显式调用窗口激活或点击操作 |
| Snapshot 主动使用系统剪贴板 | 未发现，剪贴板副作用主要在 Type、MultiEdit、Clipboard |
| 普通 App 名称直接拼接为 Shell 脚本文本 | 未发现，该路径进行应用匹配和引号处理 |
| Screenshot 覆盖已有文件 | 未发现，使用独占新建模式 |
| 默认 WatchDog 焦点轮询 | 默认关闭 |
| 正常 serve 自动注册开机启动 | 未发现，自启动属于独立 install 子命令 |
| 未经请求直接调用 Gemini/OpenAI API | 未发现，Scrape 使用 MCP Sampling |
| 直接读取 Claude 配置的正常 serve 调用路径 | 未发现，`paths.py:28-94` 存在相关路径辅助函数，但未发现正常服务路径调用 |

---

## 最终评价

| 评估项 | 原版适用性 |
|---|---|
| UIA 树解析 | 值得复用 |
| 浏览器 DOM 辅助读取 | 需要严格限制目标实例 |
| 坐标及显示器处理 | 值得复用 |
| MCP 工具注册及过滤 | 基本可用 |
| 受保护应用隔离 | 不合格 |
| 用户首次输入立即停止 | 不合格 |
| 明确同意机制 | 不合格 |
| 全局输入安全 | 不合格 |
| 禁止模型接触 Shell | 原版不合格 |
| 零遥测及网络隔离 | 需要配置和系统级限制 |
| 文件写入约束 | 需要额外隔离 |

**我的建议是保留 Windows-MCP 的 UIA 技术实现，替换原版的控制权管理、应用启动及全局输入授权机制。**

如果你们把“永远不得读取或操作受保护应用”作为硬性保证，独立虚拟机或独立交互会话比共享个人桌面上的进程过滤更可靠。仅凭已知测试 Edge PID、工具白名单以及现有环境变量，无法实现这一保证。

本次属于静态审查。没有进行运行时网络抓包、真实 MCP 调用、窗口竞争测试、输入钩子测试或 DPI 实机验证，因此不能将未发现的路径视为已经动态证明不存在。