# 19 · 两个工作窗口的 IDE 布局

> 状态：设计定稿（v0.1.16 起实现）
> 关系：`18-three-windows.md` 定义「三个窗口」，本篇定义其中 ①② 的**布局骨架**；③ 是 DSH 自己的页面，不参与。

## 为什么不自己拼 splitpanes

现在的 ①② 是「左栏 + 中央页签 + 右栏」的手写三段布局：不能拖 tab、不能把面板拖到另一侧、不能存布局、加一个面板就要改 `App.vue`。三个窗口之后每个窗口都要有 4–5 个区域、可拖拽、可折叠、布局可恢复，手写会变成第二个产品。

结论：**引入现成的 docking 库**，我们只写「面板内容 + 布局模板 + 持久化」。

## 选型（2026-12-01 实测版本）

| 库 | 版本 / 更新 | 框架 | 能不能直接用 | 结论 |
| --- | --- | --- | --- | --- |
| `dockview` + `dockview-vue` | 8.11.0 / 2026-11-29 | Vue 3（官方封装，peer `vue ^3.4`） | 是，ESM 直接 `import` | **选它** |
| `@lumino/widgets` | 2.11.0 / 2026-11-26 | 框架无关（JupyterLab 在用） | 能，但要自己写 Vue↔DOM 宿主与生命周期 | 备选（更重、更啰嗦） |
| `golden-layout` | 2.6.0 / **2023-02 停更** | 框架无关 | 能，Vue 侧要手写 | 不用（停更两年半） |
| `flexlayout-react` | 0.11.2 / 2026-11-16 | 仅 React | 不能 | 不用 |
| 自己写（splitpanes） | — | — | 只有三分栏 | 只适合固定布局 |

选 dockview 的具体理由：

1. **Vue 组件直接当面板**：`<DockviewVue … />` + `panelComponents`，不用手工 DOM 宿主（lumino 的代价）。
2. **`toJSON()` / `fromJSON()` 就是布局持久化**，正好写进 `ui_state`（`layout:ops` / `layout:record`）。
3. 拖拽、拆分、tab、浮出组（floating group）都在，且 8.11 是 2026-11 的版本，仍在活跃维护。
4. 主题用 CSS 变量，能把 VS Code 的 `--vscode-*` 语义映射过去，样式不被库绑架。

代价（写进 `docs/10-dependencies.md`）：CSS **161 KB 未压缩**（gzip 后约 20 KB），JS 侧 `dockview` + `dockview-vue` 未压缩约 2 MB、进包后按 tree-shake 实际增量要实测；不支持移动端触控拖拽（我们不做移动端）。

## 统一外壳：`web/src/shell/IdeShell.vue`

两个窗口共用同一个外壳组件，结构对齐 VS Code：

```
┌────┬──────────────┬─────────────────────────────────────┐
│ A  │ 侧栏 Sidebar │ 编辑区 Editor（dockview：tab 组）    │
│ c  │ （可折叠）    │                                     │
│ t  │              ├─────────────────────────────────────┤
│ i  │              │ 底部面板 Panel（dockview：输出/运行） │
│ v  │              │                                     │
├────┴──────────────┴─────────────────────────────────────┤
│ 状态栏 StatusBar（左：连接/编码 · 右：尺寸/延迟/版本）    │
└──────────────────────────────────────────────────────────┘
```

- **活动栏 ActivityBar**：48px 图标列，`items: {id, icon, label, badge?}[]`，点击切换侧栏视图；底部固定「命令面板」与「设置」两个入口。
- **侧栏 Sidebar**：宽度可拖（160–480），可整体折叠（`Ctrl+B`），内容由 `activeView` 决定（树 / 列表 / 表单）。
- **编辑区 Editor**：dockview 实例；窗口① 的每个终端会话一个 tab，窗口② 的每个记录/脚本一个 tab。
- **底部面板 Panel**：dockview 的第二个方向组；窗口① 放 SFTP/传输队列/扫描结果，窗口② 放运行输出与运行中心。
- **状态栏**：只读信息 + 两三个可点项（编码、布局重置）。

两个窗口的区别只在**注册了哪些面板**，外壳代码一份。

## 窗口①（设备 & 终端）的区域表

| 区域 | 内容 | 面板 id |
| --- | --- | --- |
| 活动栏 | 设备、传输、工具箱 | `ops.devices` / `ops.transfers` / `ops.toolbox` |
| 侧栏 | 连接树（分组：设备/串口/本地） | `ops.tree` |
| 编辑区 | 终端会话（每会话一个 tab，可拖出成浮动组） | `term.<session>` |
| 底部 | SFTP 双栏、传输队列、端口扫描 | `ops.sftp` / `ops.queue` / `ops.scan` |
| 右栏（可选） | 会话信息（编码、尺寸、字节计数） | `ops.sessioninfo` |

## 窗口②（记录 & 脚本）的区域表

| 区域 | 内容 | 面板 id |
| --- | --- | --- |
| 活动栏 | 记录、脚本、运行、插件面板 | `rec.docs` / `rec.scripts` / `rec.runs` / `rec.plugins` |
| 侧栏 | 记录文件树 / 脚本树 / 运行历史 | `rec.tree` / `run.tree` |
| 编辑区 | 记录文档（TipTap）、脚本（CodeMirror 6） | `rec.doc.<id>` / `run.script.<name>` |
| 底部 | 运行输出、运行中心 | `run.output` / `run.center` |
| **右侧栏** | **记录缓存站（记录条）** | `rec.strips` ← 见 `20-record-strips.md` |

## 布局持久化

- 表：`ui_state(key, value)`，键 `layout:ops` / `layout:record`，值是 dockview `toJSON()` 加 `{"v": 1}`。
- 启动：`fromJSON`，逐面板校验注册表里有没有这个 `component id`；**未知 id 丢弃**，整份 JSON 解析失败回默认布局（不阻塞启动，只在状态栏提示一次）。
- 保存：布局变化 500ms 防抖写库；窗口尺寸/位置仍走 `window:<name>` 旧键。
- 重置：状态栏「布局 → 恢复默认」+ 命令面板同名命令。

## 主题

- 两套：`axon-dark` / `axon-light`，映射 VS Code 语义变量（`--vscode-editor-background`、`--vscode-sideBar-background`、`--vscode-activityBar-background`、`--vscode-panel-border`、`--vscode-focusBorder`）。
- dockview 的 `.dockview-theme-*` 只用来做结构样式，颜色全部由我们的变量覆盖（`--dv-group-view-background-color` 等）。
- 终端配色独立（xterm theme），深浅切换时一并换。

## 命令注册表（顺带补 `docs/14` 的 🚧）

- `web/src/commands.ts`：`{id, label, keys?, group, run()}`，全局单例；活动栏、菜单、命令面板、快捷键全部读同一张表。
- `Ctrl+K` 命令面板 = 对这张表模糊过滤（这样 `docs/14` 里标 🚧 的快捷键有了统一载体，逐个补 `keys` 即可）。
- 两窗口各注册自己的命令，命令执行时**只操作本窗口**（跨窗口动作走 `18` 定义的广播链路）。

## 验收（`tools/accept_layout.py`，Linux）

1. 两个窗口都能起来，且 `dockview` 根节点存在、五个区域（활动栏/侧栏/编辑区/底部/状态栏）都可见。
2. 打开两个终端 tab → 编辑区出现两个 `[data-testid=tab]`；拖动后 `toJSON()` 顺序变化并落库。
3. 重启（同 `AXONOPS_HOME`）→ 布局与上次一致（tab 顺序、侧栏宽度、底部高度）。
4. 把 `layout:ops` 写成 `{"v":1,"bad":true}` → 启动不崩、回默认布局、状态栏提示「布局已重置」。
5. `Ctrl+B` 折叠侧栏；`Ctrl+K` 打开命令面板并能执行「恢复默认布局」。

## 迁移步骤（与 `18` 的第 1 步合并）

1. 引入 `dockview` / `dockview-vue`，写 `IdeShell.vue` 与两套默认布局模板（先只有静态面板占位）。
2. 把窗口① 的「设备树 + 终端」搬进 `IdeShell`，终端面板保持现有 `TerminalPane` 不动（只换外壳）。
3. 把窗口② 的「记录 + 脚本 + 运行」搬进去，右侧栏接记录缓存站。
4. 布局持久化 + 命令面板 + 主题。
5. 删掉旧的 `App.vue` 三段布局与 `float.html`（浮窗退役，见 `18`）。
