# 10 依赖选型与竞品调研

## 竞品：学什么、不学什么

| 产品 | 类型 | 值得借鉴 | 不学 |
| --- | --- | --- | --- |
| **MobaXterm** | Windows 终端全家桶 | 会话树 + 标签、侧边栏自动 SFTP、宏、多会话同发、X11 | 单文件大而全、界面陈旧、Windows 独占 |
| **IPOP** | 国产网络调试工具 | 网络工具箱（本机连接/路由/端口扫描/流量/抓包）、多协议终端 | Tab 堆叠、无留痕、无扩展 |
| **Tabby** | 现代开源终端 | 插件体系（前端插件）、主题、配置即代码 | Electron 体积 |
| **WindTerm** | 高性能终端 | 大输出下的流畅度、SFTP 集成 | 闭源、扩展性弱 |
| **Electerm** | 开源终端 + SFTP | 连接管理、同步（可选） | 同步带来的账号体系 |
| **Termius** | 商业跨平台 | 连接管理与团队共享 | 云依赖、订阅制 |
| **VSCode** | 编辑器 | 文件树、命令面板、扩展点（contributes） | 重量级 |

结论：**会话树 + 标签 + 自动 SFTP + 网络工具箱** 是标配，照做；**留痕** 是空白，是本工具的差异点；
**扩展点** 学 VSCode 的 `contributes` 声明式设计；**不学** 云同步与账号体系。

## 前端

| 依赖 | 版本意图 | 理由 | 许可证 |
| --- | --- | --- | --- |
| Vue 3 + Vite | 3.5 / 8.x | 团队已有模板；Vite 8 快 | MIT |
| TypeScript | 5.9 | `vue-tsc` 依赖 TS 的 JS API，TS 7 暂无（见 Axon 的坑） | Apache-2.0 |
| `@xterm/xterm` + addons（fit/search/webgl/unicode11/web-links/serialize） | 5.x | 事实标准 VT 前端；WebGL 渲染大输出 | MIT |
| TipTap 3（core + starter-kit + custom nodes） | 3.x | headless、ProseMirror schema 适合「自定义块」；MIT 核心 | MIT |
| CodeMirror 6 | 6.x | 比 Monaco 轻，Python 语法与 diff 都够用 | MIT |
| `@headless-tree/core` 或自研 | — | VSCode 式树：自研可控（虚拟滚动 + 拖拽），依赖更少 | MIT |
| Pinia / Vue Router | 3 / 4 | 状态与路由 | MIT |
| `splitpanes` | 3.x | 窗口① 左栏/终端、窗口② 树/编辑器可拖拽分割 | MIT |
| `fuse.js` | 7.x | 模糊搜索（文件树、命令面板） | Apache-2.0 |
| `diff-match-patch` | 1.x | 版本 diff | Apache-2.0 |
| `naive-ui` | 2.x | 密集表格/暗色主题开箱即用（少写样式） | MIT |

## 后端（Python）

| 依赖 | 理由 | 备注 / 许可证 |
| --- | --- | --- |
| `axon-gui >= 5.8.2` | 窗口 + 双向通道 + 事件 + Store + 崩溃恢复 | MIT |
| `axon-shell >= 0.3.3`（可选） | 无边框窗口/拖拽/原生菜单；首版不用 | MIT |
| **Node.js（内置运行时）** | 窗口③ 跑 DSH 需要 node（`vendor/node`，Linux x64 122 MB） | Node 许可证（MIT 类）；随包分发 |
| **DSH（`@deepseek-ai/dsh`）** | AI 窗口直接内嵌 DSH 的 Web UI，不自己实现对话/工具循环 | MIT；体积与裁剪见 [18](18-three-windows.md#73-体积与裁剪必须实测不许估算) |
| `asyncssh` | asyncio SSH：会话/SFTP/端口转发，**且能做服务端当测试夹具** | EPL-2.0（弱 copyleft，动态使用无传染；见下） |
| `telnetlib3` | asyncio telnet（标准库 3.13 已移除 `telnetlib`） | MIT |
| `pyserial` + `pyserial-asyncio` | 串口事实标准 | BSD-3 |
| `pywinpty` / `pty` | 本地终端（ConPTY / POSIX pty） | MIT / 标准库 |
| `pydantic` v2 | 参数 schema、配置校验 | MIT |
| `SQLAlchemy` 2（Core） | 手写 SQL + 轻映射 | MIT |
| `keyring` | 系统钥匙串 | MIT |
| `psutil` | 网络工具箱（连接/网卡/流量） | BSD-3 |
| `netifaces`（或子进程兜底） | 网卡地址 | MIT |
| `structlog` | 结构化日志 | Apache-2.0/MIT |
| `pytest` + `pytest-json-report` | 用户脚本与执行报告 | MIT |
| `textfsm` / `ttp`（可选） | 设备输出解析 | Apache-2.0 / MIT |
| `netmiko`（可选适配器） | 厂商命令库现成（华为 VRP/Cisco IOS） | MIT |
| `scapy`（**仅插件**） | 抓包/发包 | **GPLv2** —— 隔离在可选插件里，不随主程序分发 |
| `mcp`（Python SDK） | AI 工具协议 | MIT |

### asyncssh 的 EPL-2.0 意味着什么

EPL-2.0 是弱 copyleft：修改 asyncssh 源码本身需要开源修改；**通过 import 使用不要求本项目开源**，
动态链接/调用属正常使用。我们要做的是：不 fork 它、不在源码里复制它的代码片段。若法务上要求更保守，
备选是 `paramiko`（LGPL，同步模型，需要线程池包装，功能少 SFTP 断点续传要自己写）。

## 许可证合规（打包前过一遍）

| 组件 | 许可证 | 分发要求 |
| --- | --- | --- |
| PySide6 / Qt | LGPL-3.0（或商业） | **动态链接**、附 LGPL 文本、允许替换 Qt 库；不静态链接 |
| asyncssh | EPL-2.0 | 附文本与修改说明（我们不修改它） |
| TipTap / ProseMirror、xterm.js | MIT | 附版权声明 |
| scapy（可选插件） | GPL-2.0 | **不进核心**，只作可选插件独立分发 |
| psutil / pyserial 等 | BSD/MIT | 附声明 |

`tools/licenses.py` 汇总生成「关于 → 开源许可」页；打包随附许可证文本。核心依赖不引入 GPL/AGPL。

## 打包

| 项 | 选择 | 理由 |
| --- | --- | --- |
| 打包器 | PyInstaller `--onedir` | Axon 已踩过 `--onefile` 慢与 `sys.stderr is None` 的坑 |
| 版本 | 三平台（Win x64 / Linux x64 / macOS arm64） | 与 Axon 客户端同一套发布经验 |
| 自动更新 | 不做（首版） | 引入更新器会带来签名/权限问题 |

### 为什么是 PyInstaller（而不是别的）

硬约束：① QtWebEngine 的三平台资源要进包（Qt 的 `resources/`、`locales/`、`QtWebEngineProcess`）；
② 用户机器上不能有 Python；③ 构建要能在 CI 里分钟级跑完；④ 插件系统要在运行时
`import` 用户目录下的 `.py`。

| 方案 | 产物 | 启动 / 体积 | Qt hooks | 构建时间 | 结论 |
| --- | --- | --- | --- | --- | --- |
| **PyInstaller 6.22 `--onedir`** | 目录 + exe | 1–2s 量级；AxonDocs 的 Windows 包 211.6 MB（含 QtWebEngine） | `pyinstaller-hooks-contrib` 官方维护 PySide6 hook | 3–8 分钟 | **选它** |
| PyInstaller `--onefile` | 单个 exe | 每次启动解压 200MB+，首启 10s 量级（Axon 5.3.4 前实测） | 同上 | 同上 | 不选 |
| Nuitka 4.4 standalone | 编译成 C 的目录/exe | 启动通常更快、难反编译；体积与构建产物相当或略大 | `--enable-plugin=pyside6`，可用但要自己喂 `--include-data-dir` | 20–40 分钟 + MSVC/Clang | 备选（见下） |
| cx_Freeze 8.7.4 | 目录 | 与 PyInstaller 接近 | QtWebEngine 需手写包含规则 | 8–10 分钟 | 备选，但少人踩过坑 |
| Briefcase 0.4.7 | MSI / pkg / deb **安装器** | 取决于后端 | 底层仍用 PyInstaller | 分钟级 | **不是替代**：以后做安装器的外壳 |
| py2exe 0.14 | 目录 | Windows only | 无 | 分钟级 | 不选（Python 3.15 未列、维护慢） |
| 嵌入式 Python + 自写 launcher | 目录 + `python.exe` | 可控；无 bootloader，杀软误报更少 | 自己管 DLL / site-packages | 自己要写一套 | 备选（若 Defender 误杀严重） |
| conda-pack / constructor | 目录 + 安装包 | 体积 1GB 级、启动慢 | 有 | 分钟级 | 不选 |
| zipapp / shiv / pex | 单 zip | 依赖用户已装 Python | 无 | 秒级 | 不选（面向开发者，不是终端用户） |
| MSIX / 商店分发 | 安装包 | 必须签名（含 sideload） | — | — | 当前不签名，不选 |

选 PyInstaller 的真实原因只有三条：

1. **PySide6 的 hook 是官方维护的**（`pyinstaller-hooks-contrib`），QtWebEngine 的
   `QtWebEngineProcess.exe`、`locales/`、资源包都会被自动收进来；换 cx_Freeze 就要自己维护这份清单，
   每次 Qt 升级都可能漏文件，而漏文件的症状是「窗口开了、页面白」——我们已经在 Axon 上排查过一次白屏。
2. **我们有真实踩坑记录**：windowed 模式下 `sys.stderr is None` 会让 `http.server` 的
   `log_message` 每请求抛异常（表现为 `ERR_EMPTY_RESPONSE` 白屏）、`--onefile` 首启解压慢、
   `--onedir` 后恢复正常。这些结论都写进了 Axon 的教训，换个打包器要重新踩一遍。
3. **产物可读、可热修**：onedir 里 `_internal/` 是普通目录，线上出问题可以只替换前端产物或某个插件
   验证修复，而不必重新打包；`--onefile` 做不到。

### 打包用的 Python 版本 ≠ 用户支持的版本

bundle 里自带解释器，用户机器上是什么 Python 与运行无关。所以**构建固定用 3.12**
（PyInstaller 6.22 的 hook 最全、Qt 组合最稳），即使运行时声明支持 3.12–3.15。
这也是为什么 PyInstaller 对 3.15 的支持节奏不影响我们的发布。

### 什么时候改判

- **Defender/杀软误杀严重**（PyInstaller 的 bootloader 常被启发式命中，尤其是未签名 exe）→ 换
  Nuitka standalone（编译产物少一层「自解压」特征），代价是构建 20–40 分钟、CI 要装 MSVC；
- **需要源码保护**（插件作者分发闭源插件）→ 同上，Nuitka 编译后更难反编译；
- **要正式安装器**（MSI、开始菜单、卸载登记）→ 用 Briefcase 或 Inno Setup 包一层，
  **内核仍是 PyInstaller onedir**，不要为了安装器换打包器。

## 明确不引入

- 不做 Electron/Tauri（后端必须 Python）。
- 不做 Monaco（体积大、TS 服务用不上）。
- 不引入完整前端框架组件库两套（只 naive-ui，样式覆盖用 CSS 变量）。
- 不做 ORM 自动迁移（Alembic）——手写 SQL 迁移，可控。
