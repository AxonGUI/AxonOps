# 变更记录

格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号用语义化版本。

## [Unreleased]

## [0.1.15] - 2026-11-30

### Fixed

- macOS 发布包构建失败：PyInstaller 只接受 `.icns`（PNG 需要 Pillow，而打包机没装）→ release 的 macOS job 先用 `sips` + `iconutil` 把 `axonops/assets/icon.png` 转成 `build/icon.icns`，`tools/build_app.py` 只在文件存在时传 `--icon`；Linux 不再传 PNG（本来也不嵌）。v0.1.12–v0.1.14 的 release 因此一直是红的（没有任何产物），本条修复后重发。

## [0.1.14] - 2026-11-30

### Added

- 插件面板：`AxonOps.registerPanel({id, title, mount(el)})` —— 插件在界面右侧开自己的面板，DOM 与内容全归插件（宿主只给容器），`mount` 可返回清理函数；没有插件注册面板时不显示入口。
- 验收 `tools/accept_plugin_panel.py`（装示例插件 → 入口出现 → 页签标题来自插件 → 面板内容由插件绘制 → 收起），进 Linux CI。

## [0.1.13] - 2026-11-30

### Added

- 网络工具箱（底部抽屉，两个页签）：端口扫描（`22,80,8000-8010` 写法、并发 32、单端口超时 0.1–5s、一次最多 256 个端口）与会话流量（下行/上行/帧数/速率，1 秒刷新，首次采样速率记 0 而不是编数字）。

## [0.1.12] - 2026-11-30

### Added

- 记录页块拖拽重排：块左上角抓手上下移动，顺序随保存一起落盘（`.mdoc` 里的块顺序即文档顺序）。
- 首启引导：第一次打开时弹一页说明（数据目录、三个窗口的用途），`AXONOPS_SKIP_WELCOME=1` 可跳过且不写「已看过」标记。
- 应用图标：窗口图标与 Windows 可执行文件图标（Qt 绘制，不引 Pillow）。

### Fixed

- 首启引导用模态 `exec()` 会阻塞 `create_app()`，主窗口永不显示（CI 上卡死十几分钟）→ 改非模态 `open()` + 主窗口显示后再弹。

## [0.1.11] - 2026-11-30

### Added

- 插件 Web 渲染器：`AxonOps.registerRichBlock(kind, ({kind, text, el, head}) => …)` —— 插件接管某类块的标题栏与外观，正文仍由编辑器管（`contentDOM` 是壳体里的 `pre`，插件只碰外壳）。
- 示例插件 `examples/plugins/pretty-note/`；验收 `tools/accept_plugin_renderer.py`。

### Fixed

- 块节点视图只在更新时装饰、首次创建不装饰，插入的块永远没有插件徽标。

## [0.1.10] - 2026-11-30

- AI 回复改为流式：OpenAI 兼容端点走 SSE（`stream: true`），边收边把增量推给页面（`ai:chunk` 事件），落库仍以最终整段为准；scripted 提供方按 6 字符一片模拟，验收能真的看到分片。
- 新增 `StreamEnd`：流的最后一块带完整文字与工具调用，流式显示与落库只有一份真值。

## [0.1.9] - 2026-11-30

- 记录页版本历史：每次自动保存前把上一版存成快照（最多 30 版），「历史」面板可看统一 diff（`difflib`）、一键恢复到任意版本；恢复本身也进历史，所以恢复可以再恢复回去。
- 修：`doc.save` 之前不传正文纯文本，导致 `.mdoc` 的 `text` 永远为空（搜索与 diff 都读这个字段）。


格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号用语义化版本。

## [Unreleased]

## [0.1.8] - 2026-11-30

### Added

- 运行中心：底部状态栏显示「N 个运行中」，点开右侧抽屉查看正在跑/排队/最近历史，
  可取消排队或运行中的条目；历史摘要落盘到 `${state}/runs.json`（最近 200 条）。
- `tools/accept_run_center.py`：真 pytest 子进程验收（出现 → 抽屉可见 → 取消 → cancelled → 落盘），进 CI。

### Fixed

- 取消正在运行的脚本被记成 `failed`：`_execute` 只看到了非零退出码。现在记
  `cancel_requested`，状态为 `cancelled`——运行中心不该把「人按了取消」显示成失败。
- `runner` 单例在 `_load_history` 定义之前构造（模块级 NameError）；mypy 不检查
  模块级执行顺序，只有真跑起来才炸。

## [0.1.7] - 2026-11-30

### Added

- 终端搜索：`Ctrl+F` 打开搜索条，`Enter` / `Shift+Enter` 前后跳，`Esc` 关闭。
  匹配的是屏幕上显示的文字（切 GBK 后搜中文也能命中）。
- `tools/accept_terminal_search.py`：真窗口验收，覆盖「搜不到不存在的串」
  「搜得到刚注入的串」「GBK 解码后中文可搜」三种情形，进 CI。

### Fixed

- 终端面板在 `AxonInit` 完成前挂载时会永久停在「这是纯网页形态」提示上：
  第一版挂载时直接判断 `hasBackend()`，为 false 就提前 return，连数据监听都没挂。
  现在先 `await ready` 再判断。这个竞态是搜索验收注入数据收不到时暴露的。

## [0.1.6] - 2026-11-30

### Added

- 终端编码切换：UTF-8 / GBK（GB18030）/ Latin-1，右上角下拉切换。
  切换时用保留的原始字节按新编码整屏重放，已经显示成乱码的历史内容也会跟着变对。
  跨块的多字节字符用流式解码，不会在块边界出现半个字符。
- `terminal.inject` 测试钩子（需 `AXONOPS_TEST_HOOKS=1`）+ `tools/accept_terminal_encoding.py`：
  把 GBK 字节注入会话，断言「UTF-8 下是替换字符 → 切 GBK 见中文 → 切回 UTF-8 又变回替换字符」，
  作为 CI 的「终端编码验收」（Windows 与 Linux 都跑）。

### Why

国内网络设备的 `display` 输出多是 GBK，按 UTF-8 解就是一屏 `�`。只把「新数据」
按新编码解是不够的——用户往往在看到乱码之后才去切，历史内容必须一起重画。

## [0.1.5]

### 新增

- **串口连接**：协议选「串口」后，设备路径写 `COM3` / `/dev/ttyUSB0`，可设波特率与校验位；
  `pyserial` 同步读线程 + 有界队列，`interrupt()` 照常发 0x03。`tests/test_serial.py` 3 条
  （POSIX 用 pty 当假串口做真回环），`accept_m1` 新增一条「串口能连上并收发」。

### 修复

- `ConnectionStore.save()` 现在会序列化 `serial_config`（新列，老库自动迁移）。

## [0.1.4]

### 新增

- **跳板链**：SSH 连接可以经一到多跳跳板（`direct-tcpip`），档案里用 `jump_ids` 表示顺序，
  表单里多选；跳板密码优先用本次调用给的，其次钥匙串。
- 验收新增三条取证：跳板链建立会话、跳板链回显、跳板服务端收到目标端口的 `direct-tcpip` 请求。

## [0.1.3] - 2026-11-30

### 新增

- Telnet 连接（IAC 协商、NAWS 窗口大小、0xFF 转义），设备表单可选协议；`tests/test_telnet.py` 7 条、`accept_m1` 新增一条。

### 修复

- `ConnectionStore.save()` 在没传 `username` 时抛 `KeyError`（默认值表里缺这个键），顺带补 `protocol` 列与旧库迁移。

## [0.1.2] - 2026-11-30

### 文档

- README 状态段改为真实实现状态（已实现 / 未做两栏）与未签名说明；
- 新增本 CHANGELOG；
- 路线图里程碑打勾并新增「实现现状」表。

## [0.1.1] - 2026-11-30

首个三平台发布的版本。

### 新增

- 三区工作台（设备 / 终端+记录 / AI）与独立 AI 聊天浮窗（`Ctrl+Alt+A`，置顶）；
- 本地终端：Unix PTY 与 Windows ConPTY，16 ms 合帧、32 KB/帧、2 MB 环形缓冲；
- SSH：密码 / 密钥 / agent 认证，`known_hosts` 三档（strict / accept-new / off），钥匙串存密码；
- SFTP：256 KB 分块、断点续传、进度事件、进程内传输列表（可读回）；
- 记录页：文件树、TipTap 富文本、1.2 s 自动保存、`Ctrl+S`、FTS5 全文检索、写前日志恢复、四种块类型；
- 传送插件：终端「＋记录这段」→ 暂存区 → 记录页按类型插入；
- 自动化：`pytest` 子进程运行器（参数经 `AXONOPS_PARAMS`、`--capture=tee-sys`、json-report）、串行队列、结果入记录；
- 插件：`plugin.json` 校验、权限声明、安装/卸载、动作按钮；
- AI：Provider 抽象（OpenAI 兼容 + 脚本模拟）、默认关闭、按工具开关、危险操作确认门、`ai_audit` 审计表、模型工具调用走同一个确认门。

### 打包

- Windows x64：`AxonOps-windows-x64.zip`（229.2 MB）
- macOS arm64：`AxonOps-macos-arm64.tar.gz`（187.2 MB）
- Linux x64：`AxonOps-linux-x64.tar.gz`（237.8 MB）
- 产物**未签名**（Windows SmartScreen / macOS Gatekeeper 会提示，见 README）。

### 已知限制

- 跳板链、Telnet、串口尚未实现；
- xterm 的搜索、GBK 解码未做（当前按 UTF-8）；
- 传输只有上传/下载接口，没有双栏文件管理器；
- 运行中心仅在脚本页内可见，没有独立抽屉。
