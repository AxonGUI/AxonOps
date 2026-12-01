# 14 参考：术语、配置、错误码、约定

> 把散落在各篇里的「名词、键名、错误码、版本号、快捷键」收进一处，避免同一个东西三种叫法。

## 术语表

| 术语 | 含义 | 别叫成 |
| --- | --- | --- |
| **Session（会话）** | 一条到目标的连接通道（SSH/Telnet/串口/本地 PTY） | 连接、终端、窗口 |
| **Op（操作事件）** | 一次语义动作（命令/传输/脚本/面板动作），带 `kind` 与载荷 | 日志、记录 |
| **Record（记录）** | 由 Op 组成的 `.mdoc` 文档 | 报告、笔记 |
| **暂存区（pending）** | 已采集、**还没进文档**的 Op 队列 | 缓存、剪贴板 |
| **发送（flush）** | 把暂存区的 Op 插入文档光标处 | 保存、提交 |
| **传送插件（RecordHub）** | 采集 → 暂存 → 入文档 的机制总称 | 记录器 |
| **协同角色（role）** | 跨设备操作里给设备起的别名（A/B/主/备） | 分组 |
| **场景包（pack）** | 一组协议适配器 + 解析器 + 富文本块，不含内核 | 插件市场 |
| **插件（plugin）** | 第三方扩展单元，manifest + Python + Web | 脚本、宏 |
| **内核** | 会话、事件总线、记录、AI 宿主、插件加载器 | 框架 |

**窗口编号**：① 设备&终端、② 记录&脚本、③ AI（内嵌 DSH）。见 [18](18-three-windows.md)。
文档里一律用编号 + 名称，不混用「左边/右边」。

## 配置项（`~/.axonops/settings.json`）

| 键 | 类型 | 默认 | 作用 |
| --- | --- | --- | --- |
| `ui.language` | `"zh" \| "en"` | 系统语言 | 界面语言 |
| `ui.theme` | `"system" \| "light" \| "dark"` | `system` | 主题 |
| `ui.font_size.terminal` | int | 13 | 终端字号 |
| `ui.font_size.record` | int | 15 | 记录页正文字号 |
| `terminal.scrollback` | int | 10000 | 显示回滚行数 |
| `terminal.raw_buffer_mb` | int | 2 | 每会话原始输出环形缓冲 |
| `terminal.encoding_default` | str | `utf-8` | 新会话默认编码 |
| `session.auto_reconnect` | bool | true | 断线自动重连 |
| `session.reconnect_max` | int | 3 | 重连次数上限 |
| `transfer.chunk_kb` | int | 256 | 传输分块 |
| `transfer.verify_sha256` | bool | true | 传输后校验 |
| `record.autosave_ms` | int | 800 | 文档自动保存延迟 |
| `record.versions_keep` | int | 50 | 版本保留数 |
| `record.undo_depth` | int | 200 | 暂存区撤回深度 |
| `record.attachments_dir` | str | `assets` | 附件目录名 |
| `automation.timeout_s` | int | 600 | 脚本默认超时 |
| `automation.python` | str | 空 | 跑 pytest 的解释器；空 = 当前解释器（打包后是内置的） |
| `safety.danger_patterns` | list[str] | 见下 | 危险命令正则 |
| `safety.confirm_write` | bool | true | 写操作二次确认 |
| `plugins.enabled` | list[str] | `[]` | 启用的插件 |
| `plugins.dir` | str | `~/.axonops/plugins` | 插件目录 |
| `ai.enabled` | bool | **false** | 工具面总开关（关 = 不向 DSH 暴露任何工具） |
| `ai.tools` | dict[str, bool] | 全 false | 每个 MCP 工具的开关 |
| `ai.confirm_timeout_s` | int | 120 | 危险工具确认卡超时 |
| `ai.dsh_node` | str | 空 | 指定 node 可执行文件；空 = 自动探测（内置 → PATH） |
| `ai.dsh_home` | str | 空 | DSH 数据目录；空 = `<数据目录>/ai/dsh-home` |
| `performance.shared_renderer` | bool | true | ①② 共享 renderer（省 ~85 MB，代价是同生共死，靠崩溃恢复兜底） |
| `crash.recovery` | `"reload" \| "none"` | reload | 渲染进程崩溃后自动重载 |
| `crash.reload_limit` | int | 3 | 连续崩溃重载上限 |
| `privacy.redaction_extra` | list[str] | `[]` | 追加脱敏正则 |
| `diagnostics.log_level` | `"info" \| "debug"` | info | 日志级别 |

默认危险命令（`safety.danger_patterns`，不区分大小写，命中即确认）：

```
\breload\b | \breboot\b | \berase\b | \bformat\b | \bdelete\b | \bshutdown\b
\bundo\s+all\b | \bsave\b | \bwrite\s+memory\b | \bno\s+shutdown\b 之外的 \bno\s+\S+\b（提示级）
```

## 错误码

统一 `AX-<类>-<号>`，界面显示「一句话 + 该做什么」，日志里带原始异常。**不把 traceback 甩给用户。**

| 码 | 含义 | 用户该做什么 |
| --- | --- | --- |
| `AX-CON-01` | 连接超时 | 查网络/防火墙；`--doctor` |
| `AX-CON-02` | 认证失败 | 重输密码/检查密钥与 agent |
| `AX-CON-03` | 主机指纹变化 | 确认是否换过设备；不要盲目「忽略」 |
| `AX-CON-04` | 跳板链某一跳失败 | 看链路图里标红的那一跳 |
| `AX-CON-05` | 协议协商失败（老设备） | 降到 `ssh-rsa`/`diffie-hellman-group14` 等兼容算法 |
| `AX-TRM-01` | 终端通道断开 | 自动重连；超过次数手动重连 |
| `AX-TRM-02` | 编码错误 | 切 GBK/GB18030 |
| `AX-XFR-01` | 传输中断 | 断点续传或重传 |
| `AX-XFR-02` | 校验不一致 | 重传；仍不一致查链路/磁盘 |
| `AX-XFR-03` | 磁盘空间不足 | 清理或换目录 |
| `AX-AUT-01` | 脚本收集失败（collection error） | 看 stdout 前置段；检查 import 与 fixture |
| `AX-AUT-02` | 运行超时 | 调 `timeout_s` 或拆脚本 |
| `AX-AUT-03` | 设备夹具不可用 | 设备离线/被占用 |
| `AX-PLG-01` | 插件加载失败 | 看插件页错误；`--safe-mode` 对比 |
| `AX-PLG-02` | 插件 API 版本不匹配 | 升级插件或装匹配版本 |
| `AX-AI-01` | provider 未配置 | 设置里填端点/模型 |
| `AX-AI-02` | 上下文超预算 | 缩小勾选上下文 |
| `AX-AI-03` | 用户拒绝确认 | 正常路径，不是错误 |
| `AX-DAT-01` | 数据库损坏 | 用最近备份恢复；`--doctor` 查完整性 |
| `AX-DAT-02` | 迁移失败 | 已自动回滚；导出诊断包 |
| `AX-DAT-03` | 工作区被外部修改 | 选择重载/另存/合并 |

## OperationEvent `kind` 总表

| kind | 来源 | 渲染为 |
| --- | --- | --- |
| `command` | 终端 | 命令块 |
| `output` | 终端 | 输出块（ANSI 保留可选） |
| `command+output` | 终端 | 命令对卡片 |
| `transfer` | SFTP | 传输块 |
| `test-run` | pytest | 测试结果块（汇总） |
| `test-run/case` | pytest | 单元用例块 |
| `probe` | 网络工具箱 | 探测结果表 |
| `session-group` | 跨设备协同 | 协同块（带角色与顺序） |
| `note` | 用户输入 | 普通富文本 |
| `ai` | AI 助手 | AI 块（只读） |
| `error` | 任意 | 错误块 |
| `plugin.<id>.<name>` | 插件 | 插件注册的组件 |

## 格式与版本

| 版本 | 位置 | 当前 | 兼容策略 |
| --- | --- | --- | --- |
| 应用版本 | `axonops/__init__.py` 的 `__version__`（`pyproject` 用 dynamic 读） | 0.1.15 | SemVer |
| 工作区格式 | `workspace/.axonops/format.json` | 1 | 只前进；旧版拒绝打开新格式并提示升级 |
| `.mdoc` 文档格式 | 文档头 `<!-- axonops:doc 1 -->` | 1 | 只加不改；未知指令原样保留 |
| 插件 API | `plugin.json` 的 `api` | 1 | 主程序支持 `1.x`；破坏性变更升 2 |
| 备份包 | `manifest.json` 的 `format` | 1 | 只有 1 |

**兼容矩阵**（应用版本 × 插件 API）：0.1–0.x 支持 API 1；1.0 起宣布长期支持 1.x。
工作区格式升级时必须先提示「升级后旧版本无法打开」。

## 快捷键总表

状态列按当前代码（v0.1.15）核过：✅ = 已生效，🚧 = 约定但未实现（拆三窗口时一起补）。

| 范围 | 键 | 动作 | 状态 |
| --- | --- | --- | --- |
| 全局 | `Ctrl+Alt+A` | 呼出/收起 AI 浮窗（三窗口后改为 `Ctrl+Shift+A` 抬起窗口③） | ✅ |
| 终端 | `Ctrl+F` | 终端内搜索（`@xterm/addon-search`） | ✅ |
| 记录 | `Ctrl+S` | 立即 flush（写盘 + 入历史） | ✅ |
| 全局 | `Ctrl+K` | 命令面板（全局搜索/跳转） | 🚧 |
| 全局 | `Ctrl+,` | 设置 | 🚧 |
| 终端 | `Ctrl+Shift+C` / `Ctrl+Shift+V` | 复制 / 粘贴（现在走浏览器默认行为） | 🚧 |
| 终端 | `Ctrl+Shift+R` | 把当前会话尾部发到记录（迁移后是跨窗口链路 W5） | 🚧 |
| 记录 | `Ctrl+Shift+R` | 发送暂存区到光标 | 🚧 |
| 记录 | `Ctrl+Shift+E` | 发送「只看过、未发送」 | 🚧 |
| 记录 | `Ctrl+Shift+D` | 丢弃暂存区 | 🚧 |
| 记录 | `Ctrl+Shift+M` | 切换所见即所得 / 源码 | 🚧 |
| 记录 | `Ctrl+P` / `Ctrl+Shift+P` / `Ctrl+Shift+F` | 快速打开 / 命令面板 / 全工作区搜索 | 🚧 |
| 记录 | `/`（行首） | 块菜单 | 🚧 |
| 自动化 | `F5` / `Shift+F5` | 运行 / 停止当前脚本 | 🚧 |
| AI | `Ctrl+Enter` | 发送消息 | DSH 自己实现，不在我们这层拦 |

冲突规则：终端里 `Ctrl+Shift+R` 与记录页同名不同域，按焦点判定；所有快捷键可在设置里改（设置页 🚧）。

## 命名与文案约定

- 界面文案：中文用「你」，不用「您」；英文用小写动词开头（`Connect`、`Send to record`）；
- 状态词统一：`connecting / ready / closed / error`，界面译「连接中 / 已连接 / 已断开 / 出错」；
- 时间：界面显示本地时区并带 `+08:00`，存储一律 ISO-8601 带偏移；
- 大小：`KB/MB/GB`（1024 进制），不写 `K/M/G`；
- 危险操作按钮文案必须包含后果：「断开所有会话」「删除这篇记录」，不用「确定」。
