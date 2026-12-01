# 15 Windows 优先：目标平台与平台差异

> **当前验收平台：Linux**（用户 2026-12-01 定）。本文的 ConPTY/GBK/路径/权限结论仍然有效，
> 是写代码时必须遵守的约束；只是 Windows 的实机与打包验收推迟到收尾阶段，不作为当前合并门禁。

> 这一篇是**实现约束**，不是平台介绍。它回答一个问题：因为主战场是 Windows，
> 哪些设计要比"跨平台通用做法"更早、更硬地定下来。

## 为什么 Windows 优先

用户群决定：网络工程师、运维、现场交付的机器绝大多数是 Windows；`MobaXterm`、`IPOP`、
`SecureCRT`、`Xshell` 都是 Windows 先行。
所以顺序是：**Windows 首发且主测 → macOS 可用 → Linux 可用**，不是"三平台同时对齐"。

| 平台 | 支持级别 | 谁在测 | 允许的差异 |
| --- | --- | --- | --- |
| Windows 10 1809+ / 11（x64、arm64） | **一等公民** | 每个 PR 的 CI + 每个里程碑真机 | 无——这里的行为就是"标准行为" |
| macOS 12+（arm64、Intel） | 可用 | CI（真窗口冒烟 + 关键路径） | 原生菜单只有 macOS 实现；无 ConPTY |
| Linux（glibc ≥ 2.28，x64） | 可用 | CI（xcb + Xvfb） | 无 ConPTY；需要 xcb 库与 `dialout` |

**判断标准**：出现跨平台行为不一致且无法统一时，**以 Windows 的行为为准**，另外两端去适配。
例：路径分隔符、默认编码、进程终止语义、快捷键冲突。

## 1. 本地终端必须走 ConPTY，不能退回管道

xterm 里的 `vim`、`top`、`less`、全屏 TUI 都需要真 PTY（`isatty == true`、窗口尺寸、
`SIGWINCH` 等价物）。Windows 上只有 `ConPTY`（`pywinpty`）能满足。

| 场景 | 做法 |
| --- | --- |
| Windows 10 1809+ / 11 | `pywinpty.PTY.spawn(shell, dimensions=(rows, cols))` |
| 老系统或无 ConPTY | **明确不支持本地终端**，在界面上说清"这台机器需要 Windows 10 1809 以上"；不静默退回管道（管道下 vim 会乱、程序会以为自己不是终端） |
| resize | 每次面板尺寸变化 → `pty.set_size(cols, rows)`；首次 spawn 用当前行列 |
| shell 默认 | `%COMSPEC%`（cmd）优先；PowerShell 作为可选；**不要**默认 PowerShell 7（很多现场机器没有） |

POSIX 用 `pty.openpty()`，接口对齐到同一个 `LocalTerminal` 抽象，但**Windows 是默认路径**。

## 2. 编码：不要假设 UTF-8

Windows 中文环境的默认代码页是 **936（GBK）**，而 SSH 通道里是设备发来的原始字节。

- **SSH/Telnet/串口通道**：**按字节直通**，不做解码再编码（解码会破坏二进制与中文双字节）。
  屏幕上显示时才解；解码器可切换（`terminal.encoding`，默认 `auto`）。
- **`auto` 规则**：先按 UTF-8 严格解码，失败回退 `gb18030`（GBK 的超集）；
  设备侧明确声明就用声明值。界面上提供"按 UTF-8 / 按 GBK 重解码"的重放按钮。
- **本地终端（ConPTY）**：给子进程设 `PYTHONIOENCODING=utf-8`、`chcp 65001` 要谨慎
  （会改变用户 shell 的观感，默认不改）；读取端做 UTF-8 → GBK 回退。
- **文件名/路径**：内部一律 `pathlib.Path`；**落盘时用 `os.fsencode` 语义**，不要自己拼 `str`；
  存储层（SQLite/JSON）一律 UTF-8。
- **日志**：`logging` 必须显式 `encoding="utf-8"`，否则中文日志在 936 环境下会写坏。

## 3. 路径与文件名：Windows 的四个地雷

| 地雷 | 表现 | 处理 |
| --- | --- | --- |
| 大小写不敏感 | `A.mdoc` 与 `a.mdoc` 是同一个文件 | 索引与去重按 `casefold()` 比较；UI 上保留原始大小写 |
| 260 字符限制 | 深层项目路径直接创建失败 | 打包时加 `longPathAware` manifest；内部路径用绝对路径；超过 240 字符给出提示 |
| 保留名与非法字符 | `CON`、`PRN`、`AUX`、`NUL`、`COM1`…；`<>:"/\|?*`；结尾空格与点 | 创建/重命名时校验并给出可读错误，不要等 OS 抛 `OSError` |
| 文件被占用 | OneDrive 同步、杀软、另一个编辑器持有句柄 | 保存策略：写临时文件 → `os.replace`（原子）→ 失败重试 3 次（50/200/500ms）→ 仍失败则提示"文件被占用"并给路径；**不要**直接覆盖原文件 |

`os.replace` 在 Windows 上可以覆盖已存在文件，但**目标被打开时**仍然失败——所以重试是必须的，不是保险。

## 4. 进程与信号：Windows 没有 SIGTERM

| 需求 | POSIX | Windows | 我们的做法 |
| --- | --- | --- | --- |
| 优雅停止 pytest 子进程 | `SIGTERM` → 3s → `SIGKILL` | 没有信号；`terminate()` 等于 `TerminateProcess`（不跑 `finally`、不 flush） | 先试"关闭 stdin + 等待 2s"，再 `TerminateProcess`；**用 Job Object 兜底杀整棵进程树**（子进程可能 spawn 了 ssh/串口线程） |
| 判断进程是否还活着 | `kill(0)` | `OpenProcess` + `WaitForSingleObject` | 用 `psutil.pid_exists` + 状态，不用信号探测 |
| 退出时清理 | `atexit`/信号处理 | `atexit` + `QApplication.aboutToQuit` | 两条都挂；崩溃恢复靠磁盘状态重建，不靠清理钩子 |

Job Object 是硬要求：PyInstaller 打包后的 pytest 子进程如果再起子进程，`terminate()` 只杀直接子进程，
孤儿会占着串口/文件，下次启动就"设备被占用"。

## 5. 文件权限：没有 chmod 600

私钥、口令文件不能靠 `os.chmod(path, 0o600)`（Windows 上只是读写位，且对 ACL 无效）。

- 私钥落盘（仅当用户选择"保存到本机"）：`icacls <file> /inheritance:r /grant:r "%USERNAME%":R`
  （或经 `keyring` 存口令、文件本身不落盘）；
- 检测权限是否过宽：读 DACL，判"是否有非当前用户/组的读权限"，过宽就警告；
- **默认不落盘**：口令进系统钥匙串（`keyring`），私钥默认只读一次、不留副本。

## 6. 网络与本地服务

- 本地 HTTP/WebSocket 一律绑 `127.0.0.1`，不绑 `0.0.0.0`（Windows 防火墙对 `0.0.0.0` 会弹窗，
  而 `127.0.0.1` 不弹）；
- 需要局域网访问的功能（如果将来做）单独申请、单独开关，默认关；
- **抓包**要 `Npcap`（WinPcap 已停止维护）：检测不到时给出安装指引，不静默失败；
- WSL 里的服务对 Windows 侧可见性依赖 `localhostForwarding`，不要把 WSL 当跨平台保证。

## 7. 串口

- 名字是 `COM3` 而不是 `/dev/ttyUSB0`：设备面板里展示"COM3（USB-SERIAL CH340）"，用 `serial.tools.list_ports` 带描述；
- 串口独占：同一 COM 口被别的程序占用时 `PermissionError`，要翻译成"COM3 正在被其他程序使用"；
- USB 拔出：`serial.SerialException` → 会话标"设备已拔出"，自动重连只在该端口重新出现时尝试；
- CI 上用 `com0com` 造虚拟串口对；没有 `com0com` 的机器跳过并标 `SKIP`（与 AxonShell 的原生菜单同一处理）。

## 8. 打包、安装与发布

| 项 | 决定 | 理由 |
| --- | --- | --- |
| 形态 | PyInstaller **onedir** | onefile 每次启动解压 200MB+，首启 10s+（Axon 踩过） |
| 安装位置 | 默认 `%LOCALAPPDATA%\AxonOps` | `Program Files` 不可写，而我们要写工作区/日志/数据库 |
| 数据位置 | `%APPDATA%\AxonOps`（配置/日志）、工作区由用户选 | 与安装目录分离，升级不丢数据 |
| 清单 | `longPathAware` + `dpiAware=PerMonitorV2` + 请求 `asInvoker` | 长路径、高 DPI、不要求管理员 |
| 签名 | **暂不签名**（与 AxonDocs 同口径） | 用户明确"能通就行"；首次运行提示"更多信息 → 仍要运行"，文档里写清 |
| 卸载 | 保留 `%APPDATA%` 数据，除非用户勾选"同时删除" | 卸载不该丢记录 |

## 9. 界面：高 DPI、字体、输入法

- 高 DPI：Qt 侧 `AA_EnableHighDpiScaling`（Qt6 默认）+ `QGuiApplication.setHighDpiScaleFactorRoundingPolicy(PassThrough)`；
  xterm 用 `devicePixelRatio` 算字号与 `fit`，窗口换屏后重新 `fit`；
- 等宽字体链：`Cascadia Mono` → `Consolas` → `DejaVu Sans Mono`；Cascadia 在 Win11 自带、Win10 需随包；
- **输入法冲突（真实痛点）**：中文用户在终端里按 `Ctrl+Space` 是切换 IME，不是我们的快捷键；
  `Alt+Space` 是系统窗口菜单。所以：全局快捷键不用这两个；`Ctrl+Space` 在终端里**放行给系统**；
- 右键：终端里右键 = 粘贴（可关），空白处右键 = 菜单；托盘图标（🚧 未实现）提供"显示/隐藏 AI 窗口""退出"。

## 10. 测试与 CI：Windows 是主矩阵

| Job | runner | 跑什么 |
| --- | --- | --- |
| `unit` | `windows-latest` + `ubuntu-22.04` | 纯 Python 单测（解析器、路径、编码、schema） |
| `integration` | **`windows-latest`（主）** | 真实 SSH/SFTP（进程内 asyncssh 服务端）、ConPTY 本地终端、传输、pytest 运行器 |
| `ui` | **`windows-latest`** | 真窗口：三窗口骨架渲染、`isVisible`/`isExposed`、点击流（Axon 的 `run_window_visibility_test.py` 同款判据）。**当前仅在收尾阶段恢复为门禁** |
| `ui` 冒烟 | `macos-latest`、`ubuntu-22.04` | 只验"能开窗、能渲染、能关"，不做全量交互 |
| `perf` | `ubuntu-22.04` | 性能守门（Linux 稳定，Windows 抖动大，阈值另设） |
| `licenses` | `ubuntu-22.04` | 许可证清单 |

- Windows CI 上 ConPTY 可用（`windows-latest` 是 Server 2022/2025，含 ConPTY）；
- 编码测试必须覆盖 GBK：测试里构造 `"中文".encode("gb18030")` 的字节流，断言解码与显示；
- 不要在 CI 里依赖安装 Npcap / com0com，相关用例标 `SKIP` 并在真机清单里留一条。

## 11. 性能：Defender 与首启

- 首次启动会慢：PyInstaller onedir + 杀软扫描；文档给出的"冷启动 ≤2.5s"是**排除目录后**的读数；
- 安装向导最后一步建议把安装目录与工作区加入 Defender 排除（可选，不强制、不自动改系统设置）；
- 大文件传输：Windows 上 `sendfile` 语义不同，走分块读写（已设计 256KB 块），不要假设零拷贝。

## 12. Windows 验收清单（M0/M1 的硬指标）

M0 结束时必须全部成立：

- [ ] `AxonOps.exe` 在干净的 Win11（无 Python、无 VC 运行库）上双击能起窗口；
- [ ] 三个窗口各自渲染完整、`winId()` 互不相同，窗口可见（`isVisible()` 且 `isExposed()`），不是"进程在、窗口没出来"；
- [ ] 本地终端能跑 `dir`、`ping`、`vim`（ConPTY 生效：`vim` 全屏正常、`ping` 的 Ctrl+C 能停）；
- [ ] 中文设备输出（GBK 字节）显示正确，切到"按 UTF-8 重解码"不崩；
- [ ] 记录页能新建 `.mdoc`、保存、重开、内容一致；文件被占用时给出可读提示；
- [ ] 关窗退出后没有残留进程（任务管理器里无 `AxonOps*` 与孤儿 `pytest`）。

M1 结束时追加：

- [ ] SSH 连一台真交换机（华为 S 系列），`display version` 能出中文不乱码；
- [ ] SFTP 传一个 500MB 文件，进度、取消、断点续传都对，校验 sha256 一致；
- [ ] 拔网线：会话标"断开"，重连后历史缓冲还在。

## 13. 与其它篇的关系

- 终端实现细节 → [03](03-terminal.md)
- 传输与断点续传 → [04](04-transfer-conn.md)
- 插件在 Windows 上的权限 → [07](07-plugins.md)
- 安装/升级/诊断 → [13](13-operations.md)
- 测试矩阵与里程碑 → [11](11-testing-roadmap.md)
