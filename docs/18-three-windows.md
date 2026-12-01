# 三窗口重构与 DSH 内嵌（设计稿）

> 起因：现在是一窗三页签。用户要的是**三个独立顶层窗口、各一个网页**：
> 设备 & 终端 / 记录 & 脚本 / AI（AI 里直接跑完整的 DSH）。
> 本文是重构设计，落地顺序见第 10 节。验证只在 Linux（用户 2026-12-01 定）。
> 配套：[19 IDE 布局](19-ide-layout.md) · [20 记录条](20-record-strips.md) · [21 DSH 插件](21-dsh-plugin.md)。

## 1. 一句话形态

```
┌─ AxonOps 进程（一个 Python 进程，一个 Axon 通道） ───────────────────┐
│                                                                     │
│  op-ops      op-record      op-ai                                    │
│  窗口①       窗口②          窗口③                                    │
│  设备&终端   记录&脚本       DSH(完整)                                │
│  QWebEngineView ×3（同一进程，独立 renderer）                          │
└─────────────────────────────────────────────────────────────────────┘
        ▲             ▲              ▲
        └──── 共享控制器单例（terminal/record/test/ai/plugins）────┘
```

三个窗口是**三个 QWebEngineView**，分别加载三个页面；Python 侧控制器仍是单例，
数据只有一份（Python + `ui_state` 表），页面之间不互相引用、不共享 DOM。

## 2. 现状与差距

| 现状 | 目标 |
| --- | --- |
| `axonops/app.py` 只建一个主窗口，`web/src/App.vue` 里放三区 | 三个窗口，三个入口 HTML，三个 mount 根 |
| 中央是页签（终端/记录/脚本） | 页签消失；记录与脚本进窗口②，终端进窗口① |
| 右栏 `AiPane.vue` 是自研聊天 | 窗口③ 直接加载 DSH 的 Web UI，自研聊天退役 |
| 浮窗 `/float` 是第二个窗口 | 并入窗口③：DSH 窗口本身可置顶缩小，不再单独维护一套聊天 UI |
| CI 三平台都跑 UI 验收 | 只跑 Linux；多平台打包留到收尾 |

## 3. 窗口职责矩阵

| | 窗口① `op-ops` | 窗口② `op-record` | 窗口③ `op-ai` |
| --- | --- | --- | --- |
| 页面 | `ops.html` | `record.html` | `ai.html`（壳）→ DSH |
| 主要区域 | 左栏连接树 / 中间终端（可多标签点） / 底部传输与工具箱 | 左栏脚本树+记录文件树 / 中间编辑器（记录或脚本） / 底部运行中心 | DSH 全量界面 |
| 控制器 | `terminal` `connections` `transfer` `net` | `record` `test` `transfer`(只读) `plugin` | 无自有控制器，走 DSH + `axonops.mcp` |
| 事件 | `term:data` `transfer:*` `net:*` | `test:*` `record:*` | DSH 自己发；AxonOps 侧只收 `mcp` 请求 |
| 可关闭 | 否（主窗口，关掉即退出） | 是（关掉不丢数据） | 是（关掉不杀 DSH 进程，重开即重连） |
| 置顶 | 否 | 否 | 可（小窗时置顶，替代旧浮窗） |

**为什么把「脚本」放在窗口②而不是①**：脚本是「可执行的文档」，编辑体验要和记录在一起
（CodeMirror + 记录树 + 运行中心同一窗口）；窗口①是「手上正在操作的东西」，屏幕会被
终端吃掉，不适合再塞编辑器。

## 4. 进程与通道模型

- 一个 Python 进程；三个 `AxonGUI` 实例（`op-ops` / `op-record` / `op-ai`），共享同一
  `QWebEngineProfile`（缓存、cookie 共用），但**各自的 renderer 进程**（Axon 的默认模型）。
- 事件路由规则：
  1. **定向**：只影响某个窗口的 UI 状态（滚动、高亮、抽屉打开）→ 发给该 `web_name`。
  2. **广播**：数据变化三窗口都可能关心（连接列表、运行结果、记录保存）→ 逐窗口
     `dispatch_js_event`，页面各自决定要不要渲染。
  3. **禁止**：页面 A 直接 `Axon` 调页面 B 的 JS 函数（现有 `window.__*` 钩子只用于验收，
     不参与业务）。
- 单一真值：连接、会话、记录、运行、插件全部在 Python；页面只持有「正在看什么」。
  窗口关闭不丢数据，重开只做一次 `list()` 拉回。
- 验收钩子集中在 `window.__axonops`（每页一份，避免跨页依赖）。

## 5. 页面工程

```
web/
  ops.html  record.html  ai.html        # 三个入口
  src/
    shared/        axon.ts（通道封装） event.ts（订阅/派发） ui.ts（主题/快捷键）
                   termBuffer.ts encoding.ts richBlocks.ts
    ops/           main.ts OpsApp.vue DevicesPane.vue TerminalPane.vue ToolDrawer.vue
    record/        main.ts RecordApp.vue RecordPane.vue ScriptsPane.vue RunDrawer.vue
    ai/            main.ts AiShell.vue（菜单栏 + 加载态 + 失败态）
  vite.config.ts   # rollupOptions.input 三个入口；shared 不许反向 import 具体窗口
```

规则：`shared/` 不 import `ops|record|ai`；窗口之间共享代码必须下沉到 `shared/`。
构建产物 `dist/{ops,record,ai}.html` + 各自 chunk，静态服务仍是一个端口。

## 6. 跨窗口链路（必须真的连通，不能各自为政）

| 链路 | 起点 | 终点 | 机制 |
| --- | --- | --- | --- |
| 选设备 → 跑脚本 | 窗口② 脚本参数面板 | 窗口① 不需要参与 | `test.run(devices=[...])` 直接由 Python 执行（脚本走自己的连接，不占用窗口① 的交互终端） |
| 脚本运行 → 看见进度 | 窗口② | 窗口① 底部状态 | 广播 `test:started/finished`，窗口① 只在有该设备终端时提示 |
| 记录引用终端输出 | 窗口① 选中文本 | 窗口② 记录 | 快捷键 `Ctrl+Shift+Insert` → Python 侧 `record.append_text(doc_id)`（窗口② 未开则先开） |
| AI 要操作设备 | 窗口③ DSH 工具调用 | 窗口① 终端 | `axonops.mcp` 工具 → Python 侧走同一控制器；危险动作挂起，等**窗口②** 的确认条 |
| 传输完成 | 窗口① | 窗口② 记录 | 广播 `transfer:done`；记录页决定是否落一条块 |

原则：跨窗口只走 Python，不走 JS 直连；每条链路都要有验收脚本，断言「另一个窗口里
真的出现了」。

## 7. 窗口③：把 DSH 完整打包进去

### 7.1 实测事实（2026-12-01，本机 Linux）

```
$ dsh --profile web --host 127.0.0.1 --port 0 --no-open
dsh web: http://127.0.0.1:36251/?token=<随机>
```

| 事实 | 读数 | 对设计的影响 |
| --- | --- | --- |
| 可用 `--port 0` 让系统挑端口 | 起在 36251 | 我们不必自己抢端口，解析 stdout 的 URL 即可 |
| URL 带 `?token=` | 无 token 访问 `/` → **401** | 内嵌必须用**带 token 的完整 URL**，不能只加载 `http://host:port/` |
| 独立 `DSH_HOME` 能起 | 空目录 <12s 打印 URL | 可以把它指到 AxonOps 数据目录，与用户自己的 dsh 互不干扰 |
| 包体积 | `@deepseek-ai/dsh` **1.3 GB**（node_modules 926 MB，其中 `libreoffice-kit-wasm` 146 MB、`sherpa-onnx-linux-x64` 32 MB、`node-pty` 26 MB、`@img` 19 MB；`.map` 占 103 MB） | 「完整打包」= 1.3 GB + node 122 MB；必须做裁剪或用安装包外置 |
| node | 本机 v24.22.3，二进制 122 MB | 需要随包带 node（或要求系统已装） |

### 7.2 启动协议

1. `AiLauncher.ensure()`：
   - 找 node：`<bundle>/vendor/node/bin/node` → 环境变量 `AXONOPS_NODE` → `PATH`。
   - 算 `DSH_HOME = <data>/ai/dsh-home`（首次创建，写一份最小 `config`，只要求用户在里面填模型凭据）。
   - `--port 0` 起进程，工作目录 = 用户上次的 workdir（默认 `<data>/ai/workspace`）。
2. 读 stdout 直到匹配 `dsh web: (http://\S+)`（30s 超时；失败展示 stderr 尾部）。
3. `QWebEngineView.load(QUrl(token_url))`；加载完成前显示「正在启动 DSH…」骨架。
4. 心跳：每 10s `GET /api/health`（或 `/` 非 401 即活）；连续 3 次失败 → 重启一次
   （每个 AI 窗口生命周期内最多 2 次），仍失败显示错误页 + 日志路径。
5. 退出：窗口关闭只隐藏，不杀进程；应用退出 `SIGTERM` → 5s 后 `SIGKILL`；
   下次启动若 `<data>/ai/dsh.pid` 还活着则复用（进程存活 + 端口对 + token 不失效）。

### 7.3 体积与裁剪（必须实测，不许估算）

三档，按「能不能起、UI 能不能开」判定：

| 档 | 做法 | 预期体积 | 判定 |
| --- | --- | --- | --- |
| A 完整 | 直接拷 `@deepseek-ai/dsh` + node | ≈1.45 GB | 保底方案，一定能用 |
| B 去源码映射 | 删 `**/*.map`、`src/`、`docs/`、`*.md` | ≈1.2 GB | 起得来且 UI 正常才算 |
| C 去可选重件 | B + 排除 `libreoffice-kit-wasm` / `sherpa-onnx-*` / 非本平台 `@img/*-<platform>` / `node-pty` 预编译多平台 | ≈1.0 GB | 同上；**放弃这些能力要在 UI 里说明** |

裁剪脚本 `tools/vendor_dsh.py`：`npm pack` 解包 → 应用排除规则 → 起一次 `dsh web`
做冒烟（打印 URL + 401 校验）→ 写 `vendor/dsh-vendor.json`（版本、文件数、裁剪档、
冒烟时间）。CI 里跑 B 档冒烟，A 档只在本机验证（太慢）。

### 7.4 降级与错误

- 没 node / vendor 缺失：窗口③ 打开一个说明页（「未找到 DSH 运行时」+ 安装命令 +
  「下载内置运行时」按钮），**不影响**窗口①②。
- DSH 起不来：错误页展示最近 200 行日志 + 「重试」「打开日志目录」。
- DSH 起来了但用户没配模型：正常显示 DSH 自己的引导，不在我们这层拦。

### 7.5 与 AxonOps 的双向能力

- **DSH → AxonOps**：`axonops mcp` 子命令把设备操作、记录、脚本、传输暴露成 MCP 工具，
  DSH 侧作为 MCP server 接入；危险动作（写文件、执行命令、删除记录）走确认门，确认 UI
  在窗口②（记录&脚本）里弹出，超时 120s 视为拒绝。
- **AxonOps → DSH**：窗口② 的「问 AI」把当前脚本/选中记录作为上下文发一次
  （`POST /api/...`，具体端点见 DSH 文档），并在窗口③ 打开会话；不再自研聊天 UI。
- 原 `AiPane.vue` / `ai:chunk` 流式链路退役（保留 Python 侧 `ai` 控制器一段时间做兼容，
  标注 `deprecated`）。

### 7.6 安全

- 只绑 `127.0.0.1`；token 只出现在内存与 URL，不写日志、不进 `ui_state`。
- `DSH_HOME` 与用户自己的 `~/.dsh` 隔离（避免污染用户的 dsh 配置与历史）。
- 多实例：端口由 DSH 自己挑，`dsh.pid` 记录 pid + port + 启动时间，防重复起。

## 8. 窗口生命周期

- `ui_state` 增 `window:<role>` 行：`{x,y,w,h,maximized}`；打开时恢复、关闭时保存。
- 单实例：每个 role 最多一个窗口；再次「打开」= 抬起已有窗口。
- 退出语义：关窗口① = 退出应用（若有未保存记录，弹一次确认）；关②③ 只是隐藏。
- 崩溃隔离：`renderProcessTerminated`（Axon 5.8.0 已有）只重载对应窗口，另外两个不受影响——
  这正是拆窗口的收益，要在验收里证明。

## 9. 打包（Linux 先行）

```
dist/AxonOps/
  AxonOps                  # PyInstaller 主程序
  axonops/assets/          # 图标
  web/dist/                # 三个页面
  vendor/node/bin/node     # 122 MB
  vendor/dsh/              # ≤1.0 GB（C 档）或 1.3 GB（A 档）
```

- 体积预算：C 档 ≈1.15 GB 未压缩；`tar.zst` 后约 350 MB。
- 首启：不解压（onedir），直接可用；AI 窗口首次启动 DSH ≈2–12s，期间显示骨架。
- 平台：Linux x64 先做通；Windows/macOS 的 node 与 DSH 预编译件留到收尾（用户 2026-12-01 定）。

## 10. 迁移顺序（每步可验、可回退）

1. **拆窗口骨架**：三个入口 HTML、三个 `AxonGUI`、`ui_state` 几何；页面先各自只显示
   「我是窗口①/②/③」+ 健康检查。验收：`accept_three_windows.py`（三个顶层窗口标题/尺寸
   独立、关②不影响①、关①退出）。
2. **搬功能**：终端进①、记录/脚本进②（把 `App.vue` 三区拆开，逐块搬，边搬边跑既有
   `accept_m0/m1/m2/run_center/record_diff`，全部改成按窗口寻址）。
3. **内嵌 DSH**：`tools/vendor_dsh.py` + `axonops/ai/dsh.py`（B 档），窗口③ 加载 DSH；
   验收 `accept_ai_dsh.py`（PID 存在、端口监听、URL 带 token、无 token 401、关窗不杀、
   应用退出无残留）。
4. **收尾**：退役 `AiPane`/浮窗；CI 只跑 Linux；旧验收脚本改成三窗口版；README/文档同步。

## 11. 验收清单（每条都要有能红的断言）

| 编号 | 断言 |
| --- | --- |
| W1 | `AxonGUI.windows()` 返回三个名字；三个窗口的 `winId()` 互不相同 |
| W2 | 把窗口②的宽度改成 900，窗口①③ 不变 |
| W3 | 关窗口②后窗口①仍能收终端数据；再打开②时记录列表从磁盘恢复 |
| W4 | 窗口②跑一个脚本，窗口② 的运行中心出现该运行；窗口① 底部状态出现「1 个运行中」 |
| W5 | 窗口① Ctrl+Shift+Insert，窗口② 的记录里多出这段文本（窗口② 未开时先自动打开） |
| W6 | kill 窗口③ 的 renderer，只有③ 重载，①② 的终端滚动位置不变 |
| D1 | `dsh web` 子进程存在，且 `psutil.net_connections` 里有该端口在 127.0.0.1 监听 |
| D2 | 直接 `GET http://127.0.0.1:<port>/` 无 token → 401；带 token → 200 且含 DSH 根节点 |
| D3 | 关窗口③ → 进程仍活；退出应用 → 5s 内进程消失、端口释放 |
| D4 | 删掉 `vendor/dsh` 后重开③ → 出现说明页，①② 正常 |
| D5 | 重启应用 → 复用同一 `DSH_HOME`（历史会话还在） |

## 12. 风险与不做的事

| 风险 | 处置 |
| --- | --- |
| 1.3 GB 让安装包过重 | 先 C 档裁剪 + 实测冒烟；仍嫌大就改「首次运行下载运行时」（用户可否决） |
| DSH 版本漂移（rc 版本） | `vendor/dsh-vendor.json` 钉版本 + 版本不一致时提示重打包 |
| 三窗口内存（每窗一个 renderer） | 实测：三窗 ≈ 700 MB–1 GB（含 DSH）；可加 `--process-per-site` 再测 |
| DSH 的 401/token 机制变化 | 启动协议以 stdout URL 为唯一来源，不硬编码路径；冒烟断言 401/200 对 |
| 退出残留 | 退出钩子 + `dsh.pid` + 下次启动清理僵尸 |

**不做**：窗口间拖拽面板（跨窗口拖拽留到以后）；把 DSH 的 UI 拆进我们页面（内嵌 iframe
/WebView 是唯一形态——它自带路由与状态，拆不动）；自研聊天保留双轨（会两套都要维护）。
