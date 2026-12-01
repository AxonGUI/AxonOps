# 02 架构

## 一张图

```
┌─────────────────────────── Qt 窗口（一个 QWebEngineView） ───────────────────────────┐
│  Web 前端（Vue 3 + xterm.js + TipTap + CodeMirror）                                  │
│   ┌──────────────┐  ┌───────────────┐  ┌──────────────┐  插件 UI（web.js）           │
│   │ 设备操作区    │  │ 记录区         │  │ AI 区         │  ← ctx.registerPanel(...)   │
│   └──────┬───────┘  └──────┬────────┘  └──────┬───────┘                             │
└──────────┼─────────────────┼──────────────────┼──────────────────────────────────────┘
           │  Axon 通道（QWebChannel，双向，类型见 core-js 的 d.ts）
┌──────────┴─────────────────┴──────────────────┴──────────────────────────────────────┐
│  Python 服务层（AxonController：asyncio 循环 + 线程池）                                │
│  SessionHub    RecordHub     AutomationHub   AIHub      PluginHost                    │
│      │            │              │             │            │                         │
│  协议适配器      事件总线         pytest 运行器  工具路由      插件 manifest 加载        │
│  SSH/Telnet/Serial/Local                                                     │
└──────┼───────────────────────────────────────────────────────────────────────────────┘
       │
  设备（网络）、文件系统、SQLite、系统钥匙串
```

## 分层与职责

| 层 | 内容 | 不做什么 |
| --- | --- | --- |
| 视图层 | Vue 组件、xterm 绑定、TipTap 编辑器、文件树 | 不直接读文件、不碰网络 |
| 前端扩展层 | 插件 `web.js`、富文本块注册表、命令面板 | 不开新 socket |
| 通道层 | Axon `call/getVar/Event/Store` + 终端专用快通道 | 不做业务判断 |
| 服务层 | SessionHub、RecordHub、AutomationHub、AIHub、PluginHost | 不碰 DOM |
| 适配层 | `asyncssh`/`telnetlib3`/`pyserial`/ConPTY、`pytest` 子进程 | 不含 UI 概念 |
| 存储层 | SQLite（元数据/文档/审计）+ 用户目录文件 | 不存明文口令（用钥匙串引用） |

## 三条数据通路（关键设计）

### 通路 A：终端流（高频、小时延）

```
xterm onData → 16ms 合帧 → Axon call("Terminal.write", {sessionId, data}) → 会话 PTY/SSH 通道
远端输出 → 32KB 分片 → Axon call("Terminal.onData", {sessionId, chunk}) → xterm.write
```

- **合帧**：键盘输入按 16 ms 合并成一次调用（一次 `Axon call` 约 0.28 ms 摊薄成本，
  但**串行往返在这台机器上有 ~205 ms 唤醒节流**，所以绝不能每个按键一次调用）。
- **分片**：远端输出单次不超过 32 KB，避免一次调用把通道占满；`xterm.write` 自带背压。
- **背压**：前端维护未消费字节数，超过 1 MB 时发 `Terminal.ack` 停发，降到 256 KB 恢复。
- **不做** 通用 Store 里放终端数据——Store 是给状态用的，不是给流用的。

### 通路 B：操作事件流（低频、必经）

```
各功能 → RecordHub.emit(OperationEvent) → 暂存区（pending）→ 用户 flush → 文档（TipTap JSON）
```

所有功能必须经过 `RecordHub`，不允许自己写文档。这样「记录」只有一份实现。

### 通路 C：AI 工具流（低频、需确认）

```
AIHub.callTool(name, args) → 权限/开关检查 → 只读直接执行 / 危险工具弹确认
   → 执行（复用 SessionHub、RecordHub、AutomationHub 的同一套能力）→ 结果 + 审计
```

AI 不是第二套实现：它调用的是同一批 Python 能力，只是入口不同。

## 线程/事件循环模型（沿用 Axon）

| 执行体 | 跑什么 | 注意 |
| --- | --- | --- |
| Qt 主线程 | UI 事件、`AxonGUI`、`QWebEngineView` | 不能阻塞；`Future.result()` 会死锁 |
| `controller_loop_thread`（asyncio） | `async def` 控制器：SSH 会话、SFTP、事件推送 | 长任务必须 `await`，不能 `time.sleep` |
| `controller_sync_executor`（线程池） | 普通 `def` 控制器、`pyserial` 读、`pytest` 管理 | 阻塞库放这里，别堵 asyncio |

**约定**：协议会话统一在 asyncio 侧（`asyncssh`、`telnetlib3` 都是 asyncio 原生）；
串口用 `pyserial` + 线程读，读到数据后用 `loop.call_soon_threadsafe` 推进队列；
`netmiko`/`scapy` 这类阻塞库只在 executor 里跑。

## 扩展点（三类，详见 07）

| 扩展点 | 注册方式 | 例子 |
| --- | --- | --- |
| 协议适配器 | `host.register_protocol(spec)` | 一套「串口 + 自定义帧协议」 |
| 设备功能面板 | `host.register_panel(panel)` + 前端 `ctx.registerPanel` | 华为流量配置、资源监控曲线 |
| 记录块渲染器 | `host.register_rich_kind(kind)` + 前端 `ctx.registerRichBlock` | 「配置 diff」块、「测试结果表」块 |

## 进程与窗口

- **一个进程、三个顶层窗口**（`op-ops` / `op-record` / `op-ai`），各开一个 `QWebEngineView`
  加载各自页面；共享 Python 侧控制器单例，事件按 `web_name` 定向或逐窗口广播。
- 形态与理由见 [18 三窗口与 DSH 内嵌](18-three-windows.md)（用户 2026-12-01 决定：三个独立窗口，
  不是一窗三页签）；窗口数固定为 3，不做可撕出/任意增窗。

| 窗口 | 数量 | 框架 | 关键点 |
| --- | --- | --- | --- |
| ① 设备 & 终端 `op-ops` | 1 | `AxonGUI` | 主窗口，关掉即退出；连接树 + 多标签终端 + 传输/工具箱抽屉 |
| ② 记录 & 脚本 `op-record` | 0..1 | `AxonGUI` | 记录树 + 脚本树 + 双视图编辑器 + 运行中心；关掉只隐藏，不丢数据 |
| ③ AI `op-ai` | 0..1 | `AxonGUI` | 内嵌 DSH Web UI（`dsh web --port 0`，带 token 加载）；关掉只隐藏，DSH 进程存活 |

#### 实测内存（本机，xcb + Xvfb，空白页，进程树 VmRSS 求和）

| 场景 | 总计 | 第二窗增量 |
| --- | --- | --- |
| 单窗口 | 450 MB | — |
| 双窗口（默认） | 552 MB | **+102 MB** |
| 双窗口 + `--process-per-site` | 472 MB | **+17 MB** |
| 置顶（`WindowStaysOnTopHint`） | 554 MB | 0（只是窗口 flag） |

- 结论一：**置顶不花钱**，它只是窗口标志位，不新增进程。
- 结论二：浮窗的真实成本是「第二个 renderer」，默认约 100 MB；同源两窗开
  `QTWEBENGINE_CHROMIUM_FLAGS=--process-per-site` 可共享 renderer，增量降到约 17 MB。
- 取舍：共享 renderer 后两个窗口**同生共死**——一个页面崩溃两个都白。我们已经有的崩溃恢复
  （5.8.0：`renderProcessCrashed` 事件 + 自动重载 + 在飞调用 reject 成 `AxonChannelLostError`）
  正好覆盖这种情况，所以 AxonOps **默认开 `--process-per-site`**，并在设置里留开关
  `performance.shared_renderer`（默认 true）。
- 页面自身的成本（xterm 的滚动缓冲、TipTap 文档、CodeMirror）是另一笔账，按窗口各自算；
  共享 renderer 时这笔也是各算各的（同进程内的多个 tab）。


- 两个窗口共享**同一份 Python 会话状态**：AI 会话由 Python 侧 `ConversationStore` 持有，
  两边只订阅渲染；在任一边发消息都走同一个 `AiController.chat()`，天然不会分叉。
- 浮窗置顶用 `WindowStaysOnTopHint`（AxonShell 已暴露 `Axon.Window.setAlwaysOnTop`，
  `window.py:588`），配合 `Qt.Tool` 不进任务栏；关闭置顶即变普通窗口。
- 浮窗不提权：不持有独立 AI 会话，不直接执行工具；工具调用仍回主窗口的确认门。

## 单实例、并发与外部修改

- **默认单实例**：`~/.axonops/instance.lock`（PID + 启动时间）；第二次启动唤起已有实例后退出。
- `--allow-multi-instance` 只给测试用；SQLite WAL + 工作区文件锁，**不做保证**。
- **外部修改检测**：打开中的 `.mdoc` 若被外部编辑器改动（mtime/sha 变化）→ 提示
  「重新加载 / 保留我的（另存副本）/ 合并」。绝不静默覆盖。
- 后台任务（传输队列、pytest 子进程、指标采样）都在独立线程/子进程，异常不回抛主线程；
  退出时按「取消 → 等待 3 s → 强杀」收尾。

细节见 [13 运行与运维](13-operations.md)。

## 故障与恢复

| 故障 | 表现 | 处理 |
| --- | --- | --- |
| SSH 断线 | 会话变「断开」，后续调用失败 | 自动重连（可关）+ 记录一条断线事件 |
| 渲染进程崩溃 | 白窗口 | Axon 5.8 的 `renderProcessCrashed` 自动重载；文档来自磁盘，不丢 |
| 应用崩溃 | 进程退出 | 文档写前日志（`*.wal.json`）在下次启动时恢复 |
| 通道断 | Promise reject `CHANNEL_LOST` | 前端提示「连接已断开，正在重载」 |
