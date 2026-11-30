# 03 终端与协议

## 会话模型

```python
class Session(Protocol):
    id: str
    device_id: str
    kind: Literal["ssh", "telnet", "serial", "local"]
    state: Literal["connecting", "ready", "closed", "error"]

    async def open(self) -> None: ...
    async def write(self, data: str) -> None: ...  # 终端按键
    async def resize(self, cols: int, rows: int) -> None: ...
    async def close(self) -> None: ...

    # 输出通过回调：on_data(bytes) -> 由 SessionHub 分片推给前端
```

`SessionHub` 负责：建会话、查会话、广播（多会话同发）、重连、清理（见 Axon 的 `_retire` 教训：
窗口关闭要显式销毁，不能等 GC）。

## 四种协议怎么接

| 协议 | 库 | 选它的理由 | 备注 |
| --- | --- | --- | --- |
| SSH | `asyncssh` | asyncio 原生；客户端+**服务端**（自带测试夹具）；SFTP/端口转发/多路复用齐全 | 许可证 EPL-2.0（见 10） |
| Telnet | 自实现（asyncio 直连） | 标准库 `telnetlib` 已在 3.13 移除；`telnetlib3` 只用到它的一小块 IAC 状态机，自己写 80 行更可控（也少一个依赖） | 只答必答的协商：SGA 接受、NAWS 回窗口大小、其余 WONT/DONT；`argon` 见下 |
| 串口 | `pyserial` + `pyserial-asyncio` | 事实标准；跨平台 | Windows 下 COM 口、Linux `/dev/ttyUSB*`；波特率/校验/流控可配 |
| 本地终端 | **`pywinpty`（Windows ConPTY，P0）** / `pty`（POSIX，P1） | xterm 要一个真 PTY 才能跑 vim/top；Windows 是首发平台，ConPTY 是硬要求 | 用 `pexpect` 风格的 spawn，不做自研；无 ConPTY 的老系统**明确不支持**而不是退回管道（[15](15-windows.md)） |

**将来加协议**（如 RDP）不在 P0/P1：`Session` 接口留了口子，但先不实现。

## 终端数据通路（性能是这里最容易被做坏的地方）

### 输入

1. xterm `onData` 事件把按键塞进 16 ms 的合帧缓冲；
2. 一帧内的按键拼成一个字符串，一次 `Terminal.write`；
3. 特殊键（`Ctrl+C`、方向键）走同一路，不单独开调用；
4. **本地回显**：终端默认远端回显（`stty echo`），本地不做假回显——避免双字符；
   只有串口设备明确不支持回显时才启用本地回显（每个设备档案一个开关）。

### 输出

1. 适配器读到 `bytes` → 用设备档案里的编码解码（默认 UTF-8，可切 GBK/GB18030）；
2. 按 32 KB 切块，逐块 `Terminal.onData`；
3. 前端 `xterm.write(chunk, cb)`，`cb` 里回 `Terminal.ack(bytes)` 做背压；
4. 未 ack 超过 1 MB 就停读（SSH 侧 `pause_reading()`），降到 256 KB 恢复。

### 输入法、粘贴、组合键（中文用户的第一道坎）

- **IME**：xterm 的 `compositionstart/update/end` 只在**组字结束**时把结果交给 `onData`；
  组字期间显示候选浮窗（跟随光标的 `textarea`），不能把拼音逐字发到设备；
- 全角/半角、`Ctrl+Space` 切输入法在部分系统会被前端截获 → 放行，不拦；
- **粘贴**：> 8 KB 或换行 > 50 行时先弹「将粘贴 N 行，可能直接执行」确认；
  使用 bracketed paste（`\x1b[200~ … \x1b[201~`），让 vim/readline 识别为粘贴；
- **组合键**：`Ctrl+Shift+C/V` 走应用菜单不发给设备，其余透传；
- 本地回显仍默认关闭（避免双字符），串口无回显时按设备档案开启。

### 滚动缓冲与「发给记录」

- xterm 的 `scrollback` 只做显示（默认 10 000 行）；
- 记录页要的是**原始字节**，所以 `SessionHub` 额外维护一个环形缓冲（每会话最近 2 MB 原始输出），
  供「记录最后 N 行」使用；
- 记录时把 ANSI 转成 HTML（保留颜色可选），并附纯文本。

### 为什么不用 Axon Store 传终端数据

Store 是「状态同步」语义（最后一次写赢），终端是「流」语义（每次都要到）。混用会丢字节。

## 会话能力（每个会话都能被插件扩展）

```python
host.register_session_hook("after_write", my_hook)  # 发出前/后拦截，可改/可审计
host.register_session_hook("on_output", my_hook)  # 输出旁路（告警、高亮、统计）
```

用途举例：华为设备的「危险命令二次确认」（看到 `reset`/`undo`/`save` 时先问一句）、
自动给输出加高亮规则、统计每台设备发过多少命令。

## 网络工具箱（对标 IPOP 的实用功能）

| 功能 | 实现 | 说明 |
| --- | --- | --- |
| 本机连接 | `psutil.net_connections()` | 列出 TCP/UDP、PID、进程名，可排序过滤 |
| 路由表 / 网卡 | `psutil` + `netifaces`（或直接 `ip route`/`route print`） | 跨平台差异用子进程兜底 |
| 端口探测 | `asyncio.open_connection` 并发 + 超时 | 目标 IP/网段、端口列表/区间、并发数 |
| 流量统计 | `psutil.net_io_counters(pernic=True)` 采样 | 速率曲线，可开成面板 |
| 抓包 | 可选插件（`scapy`） | 需要管理员/root；**默认不装**，GPL 隔离到插件里 |
| 本机小服务 | `http.server` / TCP echo / TFTP | P2，先不做 |

工具箱的每个功能都产出 `OperationEvent`（如「探测 10.1.1.0/24 的 22 端口，3 台开放」），
所以一次探测也能一键进记录页。

### 搜索

终端里按 `Ctrl+F` 打开搜索条：输入即高亮全部命中，`Enter` 下一个、`Shift+Enter`
上一个、`Esc` 关闭。搜索匹配的是**屏幕上显示的文字**，所以切到 GBK 之后搜中文
也能命中（搜的是解码后的缓冲，不是原始字节）。

搜索用 `@xterm/addon-search`；`Ctrl+F` 通过 `attachCustomKeyEventHandler` 拦截——
按键先到终端，只在 document 上监听是收不到的。

**一个启动竞态（已修）**：终端面板可能在 `AxonInit` 完成之前挂载。第一版在挂载时
直接 `hasBackend()`，拿到 false 就写「没有后端」并返回，结果终端永久停在提示语上、
连事件监听都没挂。现在先 `await ready`（`web/src/axon.ts` 导出的初始化 Promise）
再决定；这个 bug 是被搜索验收测出来的（注入的数据面板收不到）。

### 编码（UTF-8 / GBK / Latin-1）

终端右上角有编码下拉。设备发来的字节由前端解码，后端只负责搬运原始字节。

**为什么要有「切换时整屏重放」**：用户通常是在看到一屏 `�` 之后才想起来切 GBK。
如果只对「新数据」换解码器，之前的内容还是乱码，等于没救。所以前端保留最近
1 MB 的原始字节（`web/src/rawRing.ts`），切换时按新编码整块重解、`reset()` 后重画——
ANSI 序列一起重放，颜色和光标位置不会丢。

**为什么 GBK 走 `gb18030` 标签**：GB18030 是 GBK 的超集，而 Chromium 的
`TextDecoder` 认 `gb18030`、不认 `gbk`/`csgb2312`（后两个直接抛 `RangeError`）。
统一用超集，既覆盖 GBK 也覆盖更少见的四字节字。

**块边界**：解码器按会话复用并带 `stream: true`，一个双字节字符被切在两块中间时
不会先出半个替换字符。

**验收**：`tools/accept_terminal_encoding.py` 通过测试钩子
（`terminal.inject`，需 `AXONOPS_TEST_HOOKS=1`）把 `bytes([0xd6,0xd0,0xce,0xc4])`
塞进会话——走的是和读线程同一个缓冲与合帧路径，只有「设备怎么产生这些字节」是模拟的。
断言三段：UTF-8 下是替换字符 → 切 GBK 见中文 → 切回 UTF-8 又回到替换字符。
用注入而不是在 shell 里跑命令，是因为 Windows 没有假串口、cmd 也没有可靠的方式吐任意字节；
CI 在 Windows 与 Linux 各跑一遍。

