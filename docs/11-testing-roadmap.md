# 11 测试与路线图

## 测试策略

三层，全部自动化（学 Axon 的验证台思路：**真依赖、真窗口、真协议**，不 mock 掉关键路径）。

| 层 | 工具 | 覆盖 | 判据 |
| --- | --- | --- | --- |
| 单元 | `pytest` | OperationEvent 合并、脱敏规则、参数 schema→表单、记录序列化 | 纯函数，毫秒级 |
| 集成 | `pytest` + 真 asyncio | SSH/Telnet/串口会话、SFTP 传输、pytest 运行器 | **`asyncssh` 自带服务端**：在本进程起一个 SSH server（随机端口、临时密钥、内存文件系统），不需要外网或真设备 |
| 界面 | Axon 验证台（真 `QWebEngineView`） | 三窗口布局与隔离、暂存→发送、富文本块渲染、文件树 CRUD、AI 确认门 | 页面内断言 + 截图存档 |

### 关键夹具

```python
# tests/fixtures/ssh_server.py
import asyncssh


@pytest.fixture
async def ssh_device(tmp_path):
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    server = await asyncssh.create_server(
        Server,
        "127.0.0.1",
        0,
        server_host_keys=[host_key],
        process_factory=FakeShell,
        sftp_factory=FakeSFTP,
    )
    yield f"127.0.0.1:{server.sockets[0].getsockname()[1]}", tmp_path
    server.close()
```

`FakeShell` 模拟华为 VRP 的提示符与 `display version` 输出；`FakeSFTP` 用临时目录。
这样「连不上真设备」的环境也能跑全链路。

### 串口怎么测

Linux/macOS：`pty.openpty()` 两端对接（一端给 `pyserial` 的 `serial_for_url("pty://...")`）；
Windows：用 `com0com` 虚拟串口（CI 上跳过，标 `skip(platform)`，与 AxonShell 的
`menu/native:popup` 同一处理方式）。

### 界面测试的坑（提前写下来）

- `AxonGUI` 不 `show()` 时页面照跑、断言全绿 → 可见性类断言必须走 `isVisible()`/截图；
- 主线程里等 `Future` 会死锁 → 统一 `wait_future()`（`processEvents` 轮询）；
- 保存文档的断言要等 `fsync` 完成后的 mtime，不能只看内存。

## CI

平台口径（2026-12-01）：**验收先只在 Linux**，Windows/macOS 的 job 保留但不作为合并门禁，
多平台打包留到收尾（见 [18](18-three-windows.md#10-迁移顺序每步可验可回退)）。

| job | 平台 | 内容 |
| --- | --- | --- |
| `lint` | ubuntu | `ruff` + `mypy --strict`、`vue-tsc --noEmit`、`eslint` |
| `unit` | ubuntu | pytest（矩阵 3.12 / 3.13 / 3.14 / 3.15） |
| `integration` | ubuntu | SSH/Telnet/串口夹具 + SFTP 传输（同一矩阵） |
| `ui` | ubuntu + xvfb | 真 `QWebEngineView`：三窗口交互、三窗口隔离、DSH 内嵌（迁移后） |
| `contracts` | ubuntu | `tools/check_contracts.py` 生成物不过期 |
| `spike-terminal` | ubuntu + windows 探针 | 终端数据通路探针（pty/ConPTY 读数，不是发布门禁） |
| `perf` | ubuntu | 启动/回显/吞吐/内存基准，超预算 20% 失败 |
| `build` | ubuntu（冒烟） | PyInstaller onedir 能起窗口；三平台完整打包在收尾时恢复 |

Windows/macOS 的 job 现在只在探针与既有验收上跑，**不阻塞合并**；收尾阶段恢复成门禁。
## 性能预算与守门

| 指标 | 预算 | 守门 |
| --- | --- | --- |
| 冷启动到可输入 | ≤ 2.5 s | `tools/bench_startup.py --guard`（CI `perf` job） |
| 终端回显 P95 | 本地 ≤ 30 ms、SSH ≤ 80 ms | 基准脚本，超 20% 失败 |
| 终端吞吐 | ≥ 5 MB/s 且字节一致 | 灌 100 MB 比对首尾 sha |
| 记录页打开 1 MB 文档 | ≤ 300 ms | 固定样例 |
| 常驻内存 | 单窗 ≤ 500 MB、双窗 ≤ 650 MB | 进程树 VmRSS |
| 崩溃恢复 | ≤ 5 s 可输入 | kill renderer 计时 |

## 还没覆盖的测试（写下来，免得忘）

| 缺口 | 风险 | 计划 |
| --- | --- | --- |
| 中文输入法（IME） | 高：中文用户第一条命令就可能踩 | 手工验收 + `compositionstart` 单测 |
| 终端大流量/背压 | 中：`cat` 大文件乱序 | 灌 100 MB 基准 |
| 外部修改并发 | 中：静默覆盖丢文档 | 双进程写同一文件用例 |
| 跨设备协同顺序 | 中：步骤错序 = 断网 | 假设备夹具 + 失败注入 |
| 插件崩溃隔离 | 中：一个插件拖死启动 | `activate()` 抛异常用例 |
| 大文档编辑 | 中：卡顿 | 2 MB 文档输入延迟基准 |
| 升级/迁移 | 高：迁移失败丢库 | 迁移夹具（旧 db → 新 db） |
| 高 DPI 缩放 | 低：字糊/错位 | 125%/150% 截图对比 |

## 里程碑

### M0 骨架（1–2 周）— 已完成

- [x] Axon 窗口 + 三区布局（迁移前的单窗口形态，`data-region` 可断言）；三窗口化见 M7；
- [x] 本地终端（PTY / ConPTY）打通：按键 → PTY → 回显（16ms 合帧、32KB/帧）；
- [x] `.mdoc` 存储：新建 → 保存 → 重开内容一致（原子写、中文/换行归一）；
- [x] `tools/accept_m0.py` 5/5 绿，CI 在 windows-latest 与 ubuntu-22.04 各跑一遍；
- [x] `tools/accept_terminal_encoding.py`（真 pty 写 GBK 字节，断言切换前后），同一 job 里跑；
- 插件加载器与暂存区 note → 文档，按实现顺序挪进 M2/M3（M0 只保证「窗口能开、终端能敲、文档能存」）。

实测读数（2026-11-30，本机 Linux offscreen + 真通道）：

| 检查 | 结果 |
| --- | --- |
| 主窗口可见（isVisible + isExposed） | PASS |
| 三区 DOM（devices / center / ai，迁移前形态） | PASS |
| 本地终端 `echo axon-m0` 回显 | PASS，52 字节 / 2 帧 |
| `.mdoc` 往返 | PASS，内容逐字一致 |

### M1 真设备（2–3 周）✅

- SSH（密码/密钥/agent）、Telnet（IAC 状态机、NAWS 窗口）、设备库、会话标签；断线重连未做；
- xterm 全功能（搜索、字号、复制粘贴、GBK）；
- SFTP 双栏 + 队列 + 断点续传；
- 终端适配器接进 RecordHub（`command`/`output`/命令对）；
- 验收：连真设备改配置，记录里的命令与发送字节逐字节一致。

### M2 记录页完整（2 周）✅

已落地（`feat/m2-record`）：

- 文件树 CRUD（`doc.list/create/open/save/delete`）+ 标题改名 + 删除；
- TipTap 编辑器（StarterKit），整篇 HTML 存进 `.mdoc` 的 `html` 字段（`blocks` 留给 M0 文本与迁移）；
- 自动保存（1.2 s 防抖）+ `Ctrl+S` 强制 flush + 状态行「已保存 hh:mm:ss」；
- 面板间用 `doc:changed` 事件刷新，不互相调用；
- 传送插件第一版：终端「＋记录这段」（有选区取选区，否则取最近 30 行）→ 暂存区 → 记录页「传送到记录」按顺序插成代码块 → 清空暂存区；
- 全文检索：`record/search.py`（SQLite FTS5，unicode61 分词、每词前缀匹配、`snippet(...)` 带 `<mark>`）随 `doc.list()` 增量同步；记录页搜索框只渲染 `<mark>`；
- 写前日志：`save()` 先写 `<id>.mdoc.wal` 再原子替换，成功后删日志；`listing()`/`load()` 发现日志即补写（模拟「写完日志就被杀」有测试）；
- 验收 `tools/accept_m2.py` **6/6**：树与编辑器在、新建进树、编辑器内容保存后重开一致、暂存片段能传送到记录、删除后消失。

还差：

- ~~块模型~~（已落：`web/src/axonBlock.ts`，`pre[data-kind]` 四种 kind + 插件渲染器接管外观）；
- 版本历史与 diff 已落地（`doc.versions/diff/restore`，最多 30 版，恢复本身也进历史）；
  拖拽重排（`draggable` + 手柄 + 同一条重排逻辑的按钮入口）已落地；块级模糊搜索仍未做。
  FTS5 检索与写前日志恢复已落地。

### M3 插件体系（2 周）✅

- `plugin.json` + 权限 + 生命周期；Python 与 Web 两侧 API 冻结到 `apiVersion: 1`；
- 扩展点三类都可用：动作按钮（`ctx.registerAction`）、块外观（`AxonOps.registerRichBlock`）、
  插件面板（`AxonOps.registerPanel`，容器归宿主、内容归插件）；
- 示例插件：华为流量配置（动作 + 记录块）、`pretty-note`（块外观）、`hello-panel`（面板）；
- 验收：不改主程序，只加一个插件目录，按钮/块/面板三样都能出现在界面上
  （`accept_plugin_renderer.py`、`accept_plugin_panel.py`）。

### M4 自动化（2 周）✅

- pytest 运行器（子进程 + json-report + 实时日志 + 取消）；
- 参数 schema → 表单；`device` fixture；结果表 + 插入记录；
- 验收：写一个 8 台设备的巡检脚本，全程不碰终端也能出记录。

### M5 AI（2 周）✅

- Provider 抽象 + OpenAI 兼容适配；工具注册（内建 + 插件）；
- 开关模型 + 确认门 + 审计；
- 验收：让 AI 生成一条配置命令，未确认不执行；确认后记录里出现 `ai` 块并带工具名。

### M6 打包与打磨（1–2 周）— 主干完成

- PyInstaller 三平台、图标（`tools/make_icon.py` 生成）、首启引导（`axonops/welcome.py`，只弹一次）；
- 网络工具箱（`axonops/net/scan.py` + `web/src/components/ToolDrawer.vue`）：端口扫描（≤256 端口、并发 32、超时 0.1–5s）、
  每会话上下行字节与速率（1 秒刷新），验收 `tools/accept_toolbox.py`；
- 网络工具箱（连接/路由/探测/流量）；
- 性能：10 万行输出不卡；50 个会话内存可控。

## 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| Axon 通道延迟（串行 ~205 ms） | 终端输入卡 | 16 ms 合帧 + 分片 + 背压（03 已设计）；M0 就压测 |
| 大输出内存 | 卡死/崩溃 | 环形缓冲 2 MB/会话 + xterm 滚动上限 + 前端虚拟化 |
| asyncssh EPL-2.0 | 法务顾虑 | 不 fork、不复制源码；必要时换 paramiko（成本见 10） |
| 插件生态太自由 | 主程序被拖垮 | 权限 + 独立命名空间 + 加载失败隔离；M3 前只允许内置插件 |
| 富文本 schema 演进 | 旧文档打不开 | 文档存原始 event + 版本号；未知块降级 JSON（06） |
| PyInstaller × Qt WebEngine | 打包体积/白屏 | 复用 Axon 的 `--onedir` + `sys.stderr` 补丁经验 |

## 不做（再次声明）

RDP/VNC、云端同步、移动端、多租户堡垒机、自动更新。这五条任何一条进来都会改变产品性质。

## 里程碑补充：M5 改为「AI 窗口内嵌 DSH」（2026-12-01）

- 窗口③ 是一个 `AxonGUI`，加载 DSH 的 Web UI（`dsh web --port 0 --no-open`，解析 stdout 的
  `?token=` URL 再 `load`）；
- 会话/模型/上下文由 DSH 自己管：我们不存对话、不做流式渲染（`AiPane` 退役）；
- AxonOps 侧只做三件事：MCP 工具面、逐项开关、危险动作确认门（卡在窗口②）；
- 验收：`accept_ai_dsh.py`——PID 在、端口在 127.0.0.1 监听、无 token 401 / 带 token 200、
  关窗进程存活、退出应用 5 s 内消失、删掉 vendor 时降级页不影响窗口①②。

## M4 运行中心（排队与串行）

同一时刻只跑一个脚本：两条用例同时占同一台设备时，回显会互相串。`ScriptRunner` 用一个常驻工作线程消化队列，`run()` 返回 `position`（前面还有几条，算上正在跑的那条），状态机是 `queued → running → done|failed|cancelled`。排队中的任务可以直接 `cancel`（从队列摘掉，不必等它开跑）。

界面上：提交时若 `position > 1`，日志区第一行写「第 N 位，前一条跑完才开始」，状态显示 `queued`。`script.queue` 返回「谁在跑、谁在等」，给后面的运行中心抽屉用。

## 实现现状（v0.1.15）

| 里程碑 | 状态 | 说明 |
| --- | --- | --- |
| M0 骨架 | ✅ | 三区（迁移前形态）、本地终端、`.mdoc` 存储，`accept_m0` 5/5 |
| M1 真设备 | ✅ | SSH（密码/密钥/agent/known_hosts 三档）、Telnet（IAC + NAWS）、SFTP 分块与断点续传、跳板链（direct-tcpip，多跳）、串口；`accept_m1` 13/13 |
| M2 记录页 | ✅ | 文件树、TipTap、自动保存、FTS5、写前日志、块模型、传送插件、版本历史/diff/恢复、块拖拽重排；`accept_m2` 14/14 |
| M3 插件 | ✅ | 清单校验、权限、安装/卸载、动作按钮、Web 渲染器（`registerRichBlock`）、插件面板（`registerPanel`）；`accept_plugin_renderer` / `accept_plugin_panel` |
| M4 自动化 | ✅ | 子进程 runner、参数、串行队列、用例结果入记录、运行中心抽屉（历史 + 取消） |
| M5 AI | ✅（旧口径）| 自研 Provider/确认门/审计/聊天浮窗；**正在改为内嵌 DSH**（见上节） |
| M6 打包 | ✅ | PyInstaller 三平台（带图标）、冒烟、release、首启引导、网络工具箱 |
| M7 三窗口 | 🚧 | 三窗口骨架 → 搬功能 → 内嵌 DSH → 收尾；设计见 [18](18-three-windows.md) |

（截至 v0.1.15：`pytest` **76 passed**、14 个验收脚本全 PASS、`ruff`/`mypy --strict`/`vue-tsc` 0、
`web/scripts/test-encoding.mjs` 21 条；CI 在 Linux 上跑全部 job，Windows/macOS 作探针。）
### M1 补充：Telnet（2026-11-30）

没有引 `telnetlib3`：只用到 IAC 状态机的一小块，自己写 80 行更好控——`axonops/telnet/session.py` 的 `TelnetFilter` 是纯函数（喂字节 → 应用数据 + 要回的协商字节），单独可测。

协商策略是「只答应必须答的」：SGA 接受（否则很多设备不发数据）、NAWS 回窗口大小（`resize()` 时重发）、其余一律 `WONT/DONT`（包括 ECHO——回显由设备负责）。真的乱答应一堆选项，设备反而会等你进入某个子模式。

读数：`tests/test_telnet.py` 7 条（含 0xFF 转义、子协商不泄漏、NAWS 往返）、`accept_m1.py` 9/9（新增「Telnet 能连上并回显」：终端里看不到任何 0xFF 协商字节）。
