# 04 文件传输与连接管理

## 文件传输（SFTP/SCP）

### 界面

左右双栏（本地 / 远端），支持：

- 拖拽上传下载（从系统文件管理器拖进来也算）；
- 队列面板：并发 3 个传输、可暂停/取消、失败重试；
- 进度与速率、剩余时间；
- 远端文件双击 → 在编辑器里打开（CodeMirror 6），保存时校验 mtime，冲突则提示「覆盖/另存」；
- 断点续传：按 `offset` 续写，`.part` 文件记录进度。

### 传输引擎

```python
class Transfer:
    id: str
    src: Path | RemotePath
    dst: Path | RemotePath
    total: int | None
    done: int
    state: Literal["queued", "running", "paused", "failed", "done"]
    resume_from: int = 0
```

- SSH 会话复用（同一连接多条 SFTP 请求，`asyncssh` 自带多路复用）；
- 分块 256 KB；每块完成推一次 `Transfer.progress`（前端节流到 10 Hz）；
- 失败可续：记录 `resume_from`，重试从该偏移继续；
- 校验（P1）：传输完成后可比较大小 + 可选 sha256（大文件默认只比大小）。

### 为什么不做 rsync 协议

rsync 需要在远端有 rsync 二进制 + 自定义协议实现（pyrsync 不完整）。SFTP 断点续传已经覆盖
「大文件传一半断了」这个真实痛点，投入产出比更高。

## 连接管理

### 设备与连接是两层

- **设备（Device）**：网络里的一个对象（名称、地址、厂商、型号、分组、标签、备注）；
- **连接（Profile）**：怎么登上去（协议、端口、用户名、认证方式、跳板、超时、终端编码、设备档案）。

一台设备可以有多个连接（带外/带内、跳板与直连）。记录页记的是「设备 + 连接 + 会话」。

### 跳板链

```yaml
profile: huawei-core-01
protocol: ssh
host: 10.20.1.1
auth: { method: key, key: "~/.ssh/id_ed25519", user: ops }
jump:
  - { host: 10.20.0.10, user: bastion }        # 第一跳
  - { host: 10.20.1.254, user: ops }          # 第二跳（在内网）
```

实现（v0.1.4 起可用）：`SshBackend(..., jumps=[...])` 逐跳 `asyncssh.connect`，下一跳用上一跳的
连接对象作 `tunnel`（asyncssh 的 tunnel 要的是连接对象，不是 `create_connection` 方法——传方法会报
`AttributeError: 'function' object has no attribute 'create_connection'`）。
连接档案用 `jump_ids: [跳板档案 id, ...]` 表示顺序；跳板密码优先用本次 `conn.open_ssh(jump_passwords=[...])`
给的，其次钥匙串。界面里是设备表单的「跳板（按顺序，可多选）」。

验收对跳板本身取证：跳板服务端记录收到的 `direct-tcpip` 请求，断言其中有「目标 host:port」——
没走跳板的连接不会产生这条请求（`tools/accept_m1.py` 第 5–7 条）。

不支持跳板时（老设备）退回「在跳板机上执行 `ssh` 命令行」。

### 串口（COM / ttyUSB）

```yaml
profile: switch-console
protocol: serial
host: COM3                 # Windows 写 COM3；Linux 写 /dev/ttyUSB0
serial_config: { baud: 115200, parity: none, bytesize: 8, stopbits: 1 }
```

实现（v0.1.5 起可用）：`SerialBackend` 用 `pyserial` 打开设备，读线程把字节搬进有界队列
（256 块，满了丢最旧的——串口数据可以丢，但不能把内存吃光），`read()` 每 0.25 秒最多取一块，
`write()` 直接写；`resize()` 只记尺寸，因为串口没有窗口协商（设备要 `NAWS` 的走 Telnet 那一侧）。

为什么不用 `serial.to_url()`/`serial_for_url`：它会把「设备路径 + 参数」拼成 URL 再解析，出错时
只给一句 `could not open port`，没有「哪个参数不对」；直接 `Serial(...)` 抛的异常带 errno 与设备名。

验收：POSIX 上拿 `pty.openpty()` 的从端当假串口（写主端 → 终端里看到、终端里敲字 → 主端读到），
Windows CI 上没有等价的假串口，如实打 `SKIP`，靠 `tests/test_serial.py` 的配置往返与真设备覆盖。

### 凭证

| 类型 | 存哪 | 怎么用 |
| --- | --- | --- |
| 密码 | 系统钥匙串（`keyring`），DB 只存引用 `cred:<uuid>` | 连接时取出，不落日志 |
| 私钥 | 用户目录 `~/.axonops/keys/`（0600），或直接引用 `~/.ssh/*` | `asyncssh` 读文件；支持带口令的 key（口令进钥匙串） |
| Agent | 系统 ssh-agent | `asyncssh` 支持 `agent_path` |
| 令牌（设备 API） | 钥匙串 | 面板插件通过 `host.credentials.get(ref)` 拿 |

**红线**：任何日志、记录块、AI 上下文里出现口令/私钥，都走脱敏管道（09 有规则表）。

### 主机指纹

- 默认 `known_hosts` 语义：首次连接弹指纹确认（显示 sha256），可选「记住」；
- 提供「严格/宽松/关闭」三档（宽松 = 记警告不拦，关闭 = 只在明确勾选时可用，
  界面标红，并且该会话的记录块带「未验证主机」标记）。

### 导入

- `~/.ssh/config`：解析 `Host`/`HostName`/`User`/`Port`/`IdentityFile`/`ProxyJump`；
- PuTTY/Xshell 会话导入（P2）：解析注册表或 `%APPDATA%` 配置，能导多少导多少，导入报告列明跳过项。

### 设备组与跨设备协同

**设备**（Device）= 连接参数 + 凭据引用，和 MobaXterm 的保存会话同级：

```json
{
  "id": "sw-core-01",
  "name": "核心交换机 01",
  "protocol": "ssh",
  "host": "10.0.0.11", "port": 22, "user": "admin",
  "auth": {"kind": "password", "secret_ref": "keyring:axon:sw-core-01"},
  "jump": ["bastion-01"],
  "tags": ["core", "huawei"]
}
```

- 凭据存系统钥匙串（`keyring`），库里只存引用；支持 password / private-key / ssh-agent；
- **不做**集中托管：没有"服务器替你保管所有人的设备密码"这种形态；
- 设备组 = 标签或文件夹，一键开组内全部会话；
- 广播 = 向选中的多个会话同时发一条命令（命中危险词则逐台确认）。

**跨设备协同**（链路改造、双机对接）用角色绑定：

```jsonc
// 协同场景定义
{
  "id": "link-sw01-sw02",
  "roles": {"A": "sw-core-01", "B": "sw-core-02"},
  "steps": [
    {"role": "A", "cmd": "interface GE0/0/1", "note": "先关 A 侧"},
    {"role": "A", "cmd": "shutdown"},
    {"role": "B", "cmd": "ip route-static 10.20.0.0 24 10.0.0.1"},
    {"role": "A", "cmd": "undo shutdown", "note": "再开 A 侧"}
  ]
}
```

执行：逐条（默认）或整组（危险步骤仍逐条确认）。每步产出一个带 role 的 Op，
记录页合成一个 `session-group` 块：

```markdown
:::session-group{roles="A:sw-core-01,B:sw-core-02" started="2026-11-30T22:04:11+08:00"}
A 22:04:11  interface GE0/0/1 / shutdown
B 22:04:19  ip route-static 10.20.0.0 24 10.0.0.1
A 22:04:26  undo shutdown
:::
```

pytest 侧同构：`@pytest.mark.axon(roles={"A": "sw-core-01", "B": "sw-core-02"})`，
fixture 注入 `devices: dict[str, Device]`，脚本里 `devices["A"].run(...)`。

## 端口转发

| 类型 | 用法 |
| --- | --- |
| 本地 `-L` | 本机端口 → 经会话 → 目标地址（数据库、Web 后台） |
| 远程 `-R` | 远端端口 → 回连本机（临时给人调试） |
| 动态 `-D` | SOCKS5（浏览器代理） |

转发也是会话能力，界面列出「哪条转发属于哪个会话」，会话断开时一起停。
