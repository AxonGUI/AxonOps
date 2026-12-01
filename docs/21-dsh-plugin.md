# 21 · DSH 插件：把 AxonOps 的功能变成 AI 的工具

> 状态：设计定稿（v0.1.17 起实现）
> 关系：`08-ai.md` 讲「AI 窗口怎么跑 DSH」；本篇讲**反向**——AxonOps 的功能怎么以工具形式进入 DSH，以及那个开关页签。

## 为什么要做成 DSH 插件，而不是我们自研工具面

DSH 的工具注册、权限、确认、结果卡片、会话上下文都是它自己的机制。我们如果自研一套「AI 可调用接口」，就要重复实现：工具 schema 注入系统提示词、执行策略、取消、结果渲染、审计。做成 DSH 插件，这些都白拿，我们只做两件事：

1. **把 AxonOps 的能力暴露成一组工具**（Node 半，`ctx.tools.register`）。
2. **提供一个页签**，让用户逐项开关这些工具（Client 半，`sidebar.panellist` + `main` 面板）。

## 插件形状

DSH 插件的两端（实测自 `dsh-client-ui-schedule` 的写法，2026-12-01）：

```jsonc
// package.json
{
  "name": "axonops-dsh-plugin",
  "version": "0.1.0",
  "dsh": { "client": "./lib/client/index.js" },   // 有 Client 半才写
  "peerDependencies": { "@deepseek-ai/dsh": "*" }
}
```

```ts
// src/index.ts —— Node 半（cordis 插件）
export const name = 'axonops-tools'
export const inject = ['tools', 'agents']
export function apply(ctx: Context) {
  // 每个启用的功能注册一个工具；开关变化时 dispose 再注册
}
```

```ts
// src/client/index.ts —— Client 半
ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
  name: 'sidebar.panellist',
  id: 'axonops-tools',
  order: 30,
  label: () => 'AxonOps 工具',
}, AxonOpsIcon))

ctx.slots.inject('main', () => ctx.slots.register({
  name: 'main', id: 'axonops-tools', order: 30, label: () => 'AxonOps 工具',
}, AxonOpsToolsPage))
```

`sidebar.panellist` 注册的是**活动栏图标**，`main` 是按同 id 取页面的键控槽——点图标就是把 `AxonOpsToolsPage` 挂到主区域，这就是用户要的「独立页签」。这条路径已由 DSH 自带包验证（`dsh-client-ui-schedule` 的 `TaskManagerPage` 同法注册）。

## 通信：插件 ↔ AxonOps

插件跑在 DSH 的 Node 进程里，AxonOps 是另一个进程（我们自己的）。两者用**本机回环 HTTP + 一次性 token**：

- AxonOps 侧新增控制面 `axonops/control/server.py`：只监听 `127.0.0.1`，端口随机，启动后写 `<data>/ai/control.json`（`{port, token, pid}`）；token 每次启动重生成，请求带 `X-AxonOps-Token`。
- 方法（JSON-RPC 风格，够用就好）：`tools.list`、`tools.set`、`call`（转发到既有控制器）、`record.push_strip`、`events.poll`（长轮询 20s，用于推送 `record:strips` 与确认请求）。
- 为什么不用 MCP stdio：DSH 侧要起子进程、管生命周期、处理重连；HTTP 回环对「同机两个进程」是最短路径，且能顺手给 GUI 用（同一token）。

## 工具面（按功能，逐项可关）

| 功能 | 工具名 | 读/写 | 说明 |
| --- | --- | --- | --- |
| 终端 | `axonops_terminal_open` | write | 打开会话（设备名/协议/参数） |
| 终端 | `axonops_terminal_write` | write | 发文本（危险：走确认门） |
| 终端 | `axonops_terminal_read` | read | 读尾部 N 行（来自环形缓冲） |
| 终端 | `axonops_terminal_search` | read | 在滚动缓冲里搜 |
| 连接 | `axonops_connections` | read | 列出连接与状态 |
| 连接 | `axonops_connection_upsert` | write | 新建/改连接（危险：走确认门） |
| 传输 | `axonops_upload` / `axonops_download` | write | 传输（危险：走确认门） |
| 传输 | `axonops_transfers` | read | 队列与进度 |
| 记录 | `axonops_record_push_strip` | write | **记录条接口**（`20-record-strips.md`） |
| 记录 | `axonops_record_insert` | write | 把某组/某条插进当前记录 |
| 脚本 | `axonops_run_script` | write | 跑 pytest 脚本（危险：走确认门） |
| 脚本 | `axonops_run_status` | read | 运行状态与结果 |
| 工具箱 | `axonops_scan_ports` | write | 端口扫描（危险） |

- **危险工具一律走确认门**：`call` 返回 `{pending: true, confirm_id}`，AxonOps 在窗口② 弹确认（120s 超时=拒绝），用户同意后 `call` 的结果通过 `events.poll` 推回插件，再由工具体返回给模型。这条与 `08-ai.md` 的确认门是同一套。
- 工具 `description` 由 AxonOps 侧提供（`tools.list` 里带 `description`），这样文案只维护一份。

## 页签内容（`AxonOpsToolsPage`）

```
AxonOps 工具                          总开关 [●]
────────────────────────────────────────────
终端        [开]  打开会话 / 发文本 / 读尾部
传输        [开]  上传 / 下载 / 队列
记录        [开]  记录条 / 插入
脚本        [开]  运行 / 状态
工具箱      [关]  端口扫描
────────────────────────────────────────────
状态：已连接 AxonOps（pid 4312，3 个工具启用）
```

- 开关写 `tools.set(feature, enabled)`，AxonOps 落 `<data>/ai/tools.json`；插件在 Node 半 `dispose` 对应工具的 fiber（cordis 副作用注销），再按新状态注册。
- 总开关 = `ai.enabled`（关掉 = AI 完全不能用，页面变成「AI 已关闭」）。
- 页面只读状态来自 `tools.list`，1.5s 轮询（或 `events.poll` 长轮询）；断线时显示「AxonOps 未运行」并给「重试」。

## 安装与随包分发

- 开发期：`dsh plugin add /path/to/axonops-dsh-plugin --profile web`（DSH 的 `plugin` 子命令转发给 profile 目录的 pnpm）。
- 随包：`tools/vendor_dsh_plugin.py` 把插件包放进 `<data>/ai/dsh-home/profiles/web/node_modules/axonops-dsh-plugin`，并在 profile 的 `package.json` 里加依赖；DSH 启动时按 `dsh.client` 扫描到我们的 Client 半。
- 版本对齐：插件的 `version` 与 AxonOps 的 `__version__` 共用来源，`tools/check_contracts.py` 里加一条「插件版本 == 应用版本」。

## 安全边界

- 控制面**只绑回环**，token 放 `<data>/ai/control.json`（文件权限 0600，Windows 用 ACL 收紧）。
- 工具执行仍走 AxonOps 自己的控制器（连接、会话都受原有约束），插件不能绕过确认门。
- 插件里没有「任意命令执行」工具——AI 要跑命令只能走终端会话（可被用户看见、可断开）。

## 验收（`tools/accept_dsh_plugin.py`，Linux）

1. 起 AxonOps（临时 `AXONOPS_HOME`）+ 起 DSH（`DSH_HOME` 指向临时目录，插件已 vendor）→ DSH web 起来。
2. 页面里 `[data-testid=sidebar-panel][data-id=axonops-tools]` 存在；点开后能看到 5 个功能行。
3. `tools.list` 返回 13 个工具；关掉「传输」后 `tools.list` 少 3 个（上传/下载/队列），再打开恢复。
4. 调 `axonops_terminal_read`（只读）→ 拿到会话尾部文本；调 `axonops_terminal_write` → 页面② 出现确认框，拒绝后工具体返回 `{denied: true}`。
5. 杀掉 AxonOps → 页签显示「未运行」，不再抛异常；重启后自动恢复（1.5s 内）。
