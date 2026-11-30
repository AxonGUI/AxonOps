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
| `splitpanes` | 3.x | 三区可拖拽分割 | MIT |
| `fuse.js` | 7.x | 模糊搜索（文件树、命令面板） | Apache-2.0 |
| `diff-match-patch` | 1.x | 版本 diff | Apache-2.0 |
| `naive-ui` | 2.x | 密集表格/暗色主题开箱即用（少写样式） | MIT |

## 后端（Python）

| 依赖 | 理由 | 备注 / 许可证 |
| --- | --- | --- |
| `axon-gui >= 5.8.2` | 窗口 + 双向通道 + 事件 + Store + 崩溃恢复 | MIT |
| `axon-shell >= 0.3.3`（可选） | 无边框窗口/拖拽/原生菜单；首版不用 | MIT |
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

## 明确不引入

- 不做 Electron/Tauri（后端必须 Python）。
- 不做 Monaco（体积大、TS 服务用不上）。
- 不引入完整前端框架组件库两套（只 naive-ui，样式覆盖用 CSS 变量）。
- 不做 ORM 自动迁移（Alembic）——手写 SQL 迁移，可控。
