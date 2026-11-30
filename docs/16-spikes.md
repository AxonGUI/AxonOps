# 16 实现前的探针（spike）

> 目的：在写 M0 之前，把「可能推翻设计」的三件事先跑通，结论落成可复跑的脚本。
> 探针代码在 `spikes/`，CI 里每次推送都跑。

## 已跑通：asyncssh 同进程双角色

`spikes/spike_ssh/spike.py`（CI: `spikes` job，Windows + Linux × Python 3.12/3.15）。

要验证的三件事，结果全部成立：

| 问题 | 结果 |
| --- | --- |
| 一个进程能不能起真 SSH 服务端当「设备」 | 能（`asyncssh.create_server` + 自定义 `SSHServerSession`） |
| 客户端的交互 shell 能不能像真设备一问一答（含中文） | 能：`display version` 回 VRP 版本、中文「设备型号」、提示符 `<S5735>` |
| 端口转发（`direct-tcpip`）能不能同进程打通 | 能：经 SSH 转发读到本地 HTTP 的 `200 OK`；服务端需实现 `connection_requested` |

踩到的两个坑（已写进脚本注释，避免 M0 重踩）：

1. `session_requested` 只覆盖 shell；`conn.run()` 走 `exec`，要在 session 里实现
   `exec_requested()` 并返回 `True`，否则 `ChannelOpenError: Session request failed`；
2. exec 的输出与 `exit()` **不能在 `exec_requested` 里同步写**——请求回包还没发出去，
   客户端会一直等。要 `loop.call_soon(...)` 推到下一轮再写。

**对 M1 的意义**：集成测试不需要网络、不需要真交换机、不需要 root；设备命令集写成
Python 类即可。M1 的 `fixtures/device.py` 直接把这个脚本泛化。

## 已跑：本地终端 × Axon 通道（Linux pty，2026-11-30）

脚本 `spikes/spike_terminal/spike.py`，页面 `spikes/spike_terminal/web/index.html`。
页面不做终端仿真（渲染是 xterm 的事），只验数据通路：

- Python → JS：`AxonEvent.dispatch_js_event`，base64 分片，16ms 合帧，每帧上限 32KB；
- JS → PY：控制器方法 `terminal.key(key)`（`Ctrl+C` → `0x03`，方向键 → `ESC[A` 等）。

**读数（Python 3.12.15 / PySide6 6.11.1 / offscreen，100×30 PTY）**

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 通道就绪 | PASS | `AxonInit()` 完成 |
| 命令回显 | PASS | `echo axon-ok` 原样回来（含 bash 的 bracketed-paste 转义 `\x1b[?2004l`） |
| PTY 语义 | PASS | `sys.stdin.isatty() and sys.stdout.isatty()` → `True`（不是管道） |
| Ctrl+C | PASS | `time.sleep(30)` 被打断，回显 `^C` + `KeyboardInterrupt` |
| 2MB 输出 | PASS | 1.91MB / 4.88s = **0.39MB/s**，69 帧（32KB/帧，16ms 合帧） |
| resize | PASS | `TIOCSWINSZ` 120×40，不崩 |

**分片大小对吞吐的影响**（同一通道，直接发事件，不经过 PTY）

| 分片 | 同步开销 | 端到端 |
| --- | --- | --- |
| 1 KB × 20 | 0.1ms/次 | 0.46MB/s |
| 32 KB × 20 | 0.1ms/次 | **1.23MB/s** |
| 256 KB × 20 | 0.4ms/次 | 30s 内只收到 0.67MB（**卡住**，不要用） |

**结论**：终端数据通路可用，**每帧 32KB + 16ms 合帧**定为默认值；256KB 一次性下发会卡死，
必须分片（这与 04 里「传输块 256KB」是两回事：那是 SFTP 的块，不是通道的单条消息上限，
SFTP 走的是 `axon://` 资产 + Python 侧自己切块）。

### Windows ConPTY（CI windows-latest，2026-11-30）

同一脚本，`WinConPty` 走 pywinpty 3.1.2 的 `PTY.read(blocking=False)`，起 `cmd.exe`：

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| 命令回显 | PASS | `echo axon-ok` 回来（cmd 会先回显命令行本身） |
| PTY 语义 | PASS | `isatty` → `True`（ConPTY 生效，不是管道） |
| Ctrl+C | **SKIP** | 写 `0x03` **没有**触发 `CTRL_C_EVENT`：CI 实测 13.7s 后 shell 仍无响应。待 win-axon 真机复核（可能是 pywinpty 该版本不转译控制字符，或需要 `GenerateConsoleCtrlEvent`） |
| 2MB 输出 | PASS | 1.91MB / 5.59s = **0.34MB/s**，68 帧 |
| resize | PASS | 120×40，不崩 |

**结论**：Windows 侧数据通路成立（回显、isatty、吞吐、resize 全过），唯一未闭环的是 Ctrl+C
的语义。这条必须在 M1 之前解决——终端里不能中断等于不能用。两个候选方案：① 用
`GenerateConsoleCtrlEvent(CTRL_C_EVENT, 0)`（需要进程组句柄，ConPTY 下可行）；② winpty 换成
`pywinpty` 的 `PTY.write` + `` 之外的控制通道。**已标 SKIP，不当作通过。**

**还没验的**：`vim`/`top` 这类全屏 TUI 的真实刷新（依赖 xterm 渲染，本探针不画终端）、
中文输入法、8MB 级输出、Windows 下 Ctrl+C（见上）。

## 待跑：TipTap 自定义块往返与性能

要验证：① 自定义节点（命令块/输出块/传输块/测试结果块）序列化 → 反序列化内容一致；
② 1MB 文档（约 2000 个块）打开、滚动、编辑的耗时。

判据：往返 JSON 深度相等；1MB 文档首屏 ≤300ms、滚动不掉帧。

## 结论怎么用

- 探针结果**可以推翻设计**：例如 ConPTY 在 QtWebEngine 里若吞吐不达标，就要改成
  「xterm 走 WebSocket 直连本地 relay」而不是 Axon 通道；
- 结论写进本篇 + `docs/notes/verified`（等文档站有位置时），代码留在 `spikes/` 供回归。

## M0 实做读数（2026-11-30）

把探针搬成正式模块时踩到的四个坑，都是「探针能跑、产品跑不起来」的类型：

| 现象 | 根因 | 修法 |
| --- | --- | --- |
| 终端 `frames=0`、`bytes=0`，按键有反应但没回显 | `QTimer` 在控制器线程创建，而控制器同步方法跑在 `ThreadPoolExecutor` 里——那个线程没有事件循环，计时器永不触发 | 合帧改用独立线程（16ms `Event.wait`），与线程模型解耦 |
| `window.__termText` 里搜不到明文 | 事件传的是 base64，界面直接用原文累加 | 前端先解码再累加，验收看解码后的文本 |
| `runJavaScript` 返回数组/对象时得到空字符串 | PySide6 6.11 的返回值序列化限制 | 统一 `JSON.stringify(...)` 再 `json.loads`；语句型脚本另走一个不包裹的通道 |
| 窗口 `url()` 为空、页面空白 | 验收脚本为了抓 console 调了 `setPage(new Page(view))`，把已经开始的加载换掉了 | 不要事后换 page；要抓 console 就在建窗口前换 |
| Chromium 起不来（root） | 容器里以 root 跑，sandbox 不可用 | 验收/CI 设 `QTWEBENGINE_DISABLE_SANDBOX=1`（生产不设） |

## M1 第一片：SSH 会话（实现后读数）

把 asyncssh 包进 `Backend` 抽象，复用 M0 的合帧/分片逻辑，终端代码一行没改。

- 结构：`SshBackend` 起一个专用事件循环线程；读由后台协程搬进 `queue.Queue`，写与改窗口走 `call_soon_threadsafe`——同步的读线程和协程互相不阻塞。
- known_hosts 三档：`strict`（`~/.ssh/known_hosts`，与 OpenSSH 共用）、`accept-new`（首次信任并写回）、`off`；非 22 端口写成 `[host]:port`。
- `tools/accept_m1.py`（真通道，Linux offscreen）：**6/6**——`conn.save` 拿到 id、`conn.list` 含新档案、`conn.open_ssh` 建会话、`echo hello-m1` 回显到页面（30 字符）、accept-new 写入 known_hosts、`conn.delete` 删除。
- 单测 `tests/test_ssh.py` 5 条（同进程 asyncssh 服务端当设备）：回显、resize 不炸、错密码 `PermissionDenied`、strict 拒未知主机、accept-new 记录后 strict 可连。
- 三个真坑：
  1. `close()` 不能等收尾协程的结果——协程里要 `loop.stop()`，外面 `.result()` 会互相等死。改成投递后不等，靠线程 join。
  2. 关连接要传原始的 `conn`：先把 `self._conn = None` 再进协程，协程里读到的就是 None，结果连接没关、测服务端 `wait_closed()` 挂 5 秒。
  3. Python 3.15 的惰性导入：`concurrent.futures.ThreadPoolExecutor` 若第一次在后台线程里取，拿到的是 `lazy_import` 对象而不是类（asyncssh 建服务端会用它），报 `'lazy_import' object is not callable`。主线程先建一个再销毁即可。

## M1 第一片：SSH / SFTP（2026-11-30 实测）

| 项 | 读数 | 说明 |
| --- | --- | --- |
| SSH 回显（Linux offscreen） | PASS · 30 字符 | asyncssh 同进程服务端，真通道往返 |
| SSH 回显（Windows runner） | PASS | 同一套验收在 windows-latest 上跑 |
| known_hosts `strict` 拒未知主机 | PASS | `HostKeyNotVerifiable` 原样抛给用户 |
| known_hosts `accept-new` 落盘 | PASS | `[host]:port` 形式，非 22 端口也对得上 |
| SFTP 1 MiB 往返 | PASS | 256KB 分块，sha256 一致 |
| SFTP 断点续传 | PASS | 远端已有 1000 字节 → `resumed_from=1000` |
| 进度回调 | PASS | 末值 `(600000, 600000)` |
| `mypy --strict` / `ruff` / `vue-tsc` | 0 / 0 / 0 | 22 文件 |

### 踩坑：Windows 上 proactor 的 `close()` 会卡死

现象：CI 的 Windows job 上，SFTP 上传 600KB 卡满 600 秒后 `TimeoutError`。用
`faulthandler.dump_traceback_later(90)` 打栈，看到 SSH 线程停在：

```
run_loop → run_forever → _run_once → _upload (sftp.py:64 async with sftp.open)
  → asyncssh/sftp.py:5091 open → 3012 open → logging.debug1 → logging.log
  → base_events.__del__ → proactor_events.close → windows_events.close → _poll
```

即：一个被遗弃的事件循环在 SSH 线程里被 GC，`ProactorEventLoop.close()` 卡在 `_poll`。
本机从没出现（Linux 是 selector 实现）。

两条修法一起上：

1. 显式关循环：`SshBackend.close()` 在 join 后 `loop.close()`，测试夹具同样——别等 GC；
2. Windows 上改用 `WindowsSelectorEventLoopPolicy`：SSH 只需要 socket，不需要 proactor；
   `new_event_loop()` 之前设 policy，测试与产品一致。

外加 `pytest-timeout`（90 秒、thread 方法）兜底：以后挂死 90 秒就判死并打栈，不再拖到 6 小时上限。
