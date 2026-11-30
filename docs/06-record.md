# 06 记录页与传送插件

> 需求原话：「不是自动记录，而是右侧点击按钮或快捷键，将还没有发送的操作记录发过来」。
> 这一条决定了整个设计：**采集是自动的，入文档是手动的**。

## 状态机

```
        emit()                flush()                undo()
功能 ──────────► 暂存区（pending）──────────► 文档（TipTap JSON）────► 暂存区
                  ▲   ▲                        │
        discard() │   │ 自动滚动查看            │ 自动保存（debounce 800ms）
                  └───┴────────────────────────┘
```

- **采集自动**：每个功能发生操作时立刻 `emit`，进暂存区（内存队列 + 落盘 journal）；
- **入文档手动**：`Ctrl+Shift+R` 或右下角「发送 N 条」；
- **发送后清空暂存**，但保留最近 200 条撤回记录（`Ctrl+Z` 只撤文档，不动设备）。

暂存区不是「日志」：它只保留**还没被记录**的操作，一旦发送就清空，避免重复插入。

## OperationEvent（唯一的数据契约）

```jsonc
{
  "id": "01J9Z3K8Y7",              // ULID，单调、可排序
  "ts": "2026-11-30T10:12:33.412+08:00",
  "kind": "command",                // 决定用哪个富文本组件渲染
  "origin": {"device": "huawei-core-01", "session": "s-3f2a", "profile": "ssh/key"},
  "title": "display interface brief",
  "payload": { "text": "display interface brief\n", "encoding": "utf-8" },
  "assets": [],                     // 附件（截图、传输的文件、抓包）
  "redactions": ["password"],       // 命中的脱敏规则，渲染时标注
  "tags": ["config", "huawei"],
  "correlation": {"parent": null, "run_id": null}
}
```

`kind` 的首批取值与组件：

| kind | 富文本组件 | 显示 |
| --- | --- | --- |
| `command` | 命令块 | 等宽、可复制、带设备标签与时间 |
| `output` | 输出块 | 保留 ANSI 颜色（可关）、自动折叠超过 200 行 |
| `command+output` | 命令对块 | 一条命令 + 紧随的输出，合成一个卡片（默认） |
| `transfer` | 传输块 | 文件名、方向、大小、耗时、校验结果 |
| `test-run` | 测试结果块 | 汇总 + 可展开的用例表（通过/失败） |
| `probe` | 探测块 | 端口扫描/连通性结果表 |
| `note` | 普通富文本 | 用户自己的说明 |
| `ai` | AI 块 | 问的是什么、引用了哪些上下文、答复（只读） |
| `error` | 错误块 | 异常类型、设备返回、重试按钮 |

**插件可以新增 kind**：`register_rich_kind`（后端声明 + 前端注册组件），见 07。
未注册的 kind 落到通用 JSON 块，不会丢数据。

## 传送插件（RecordHub）

「传送插件」是这套采集机制的正式名字：**所有功能都必须接进来**，否则它就不能被记录。

### 后端接口

```python
class RecordHub:
    def emit(self, event: OperationEvent) -> None: ...
    def pending(self, since: str | None = None) -> list[OperationEvent]: ...
    def flush(self, ids: list[str] | None = None, *, mode: FlushMode = "all") -> FlushResult: ...
    def discard(self, ids: list[str]) -> None: ...

class FlushMode(StrEnum):
    ALL = "all"          # 暂存区全部
    UNSEEN = "unseen"    # 只看过页面但没发送的
    SELECTED = "selected" # 用户在暂存列表里勾的
```

### 采集适配器（每个功能一个）

```python
@host.record_adapter("terminal")
class TerminalAdapter:
    def attach(self, hub: RecordHub, sessions: SessionHub) -> None:
        sessions.on_command(self._on_command)   # 用户回车
        sessions.on_output(self._on_output)     # 设备返回（按块聚合）

    def _on_command(self, session, line: str) -> None:
        hub.emit(OperationEvent(kind="command", origin=session.origin, payload={"text": line}))

    def _on_output(self, session, chunk: str) -> None:
        hub.merge_into_last_output(session.id, chunk)   # 合并到上一条 command 的输出里
```

内建适配器：`terminal`（命令/输出）、`transfer`（SFTP）、`automation`（测试）、
`toolbox`（探测）、`ai`（AI 动作）、`notes`（用户手动）。**没有适配器的功能不允许上线**——
这条写进插件评审清单。

### 合并规则

- 同一会话、同一条命令之后 800 ms 内的输出，合并进同一个事件（避免每个字符一条）；
- 提示符出现（正则来自设备档案）即认为输出结束；
- 超过 32 KB 截断并标记「已截断，完整输出在 run 日志」。

## 富文本渲染

编辑器用 **TipTap 3**（ProseMirror），每种 `kind` 是一个自定义 Node，`nodeView` 用 Vue 组件：

```ts
// web/src/record/nodes/command.ts
export const CommandBlock = Node.create({
  name: "axonCommand",
  group: "block",
  atom: true,
  addAttributes: () => ({ event: { default: null } }),
  parseHTML: () => [{ tag: "div[data-axon-command]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", mergeAttributes(HTMLAttributes, { "data-axon-command": "" })],
  addNodeView: () => VueNodeViewRenderer(CommandBlockView),
})
```

**注册表**让插件能加组件，而不改核心代码：

```ts
ctx.registerRichBlock({
  kind: "traffic-panel-snapshot",
  component: TrafficSnapshot,        // Vue 组件
  toJSON: (event) => ({ kind: event.kind, event }),
})
```

文档存储的是带 `event` 属性的节点（event 内容原样保留），所以：
**编辑器版本升级不会破坏旧文档**；渲染器升级只影响显示。

### 编辑体验

- 块可以折叠、可以删除、可以拖到别处（ProseMirror 拖放）；
- 块旁边有「复制命令」「复制输出」「只看命令」三个快捷操作；
- 相邻的 `command`+`output` 自动合成「命令对」卡片（可拆开）。

## 文件树（VSCode 式）

目录 = 工作区里的普通文件夹，文档 = `.mdoc`（JSON）+ `assets/` 附件：

```
workspace/
├─ 2026-11/                      # 按月份分文件夹（用户可改）
│  ├─ huawei-核心-变更.mdoc
│  └─ assets/
│     └─ 01J9Z3….png
├─ 巡检模板.mdoc
└─ .axonops/
   ├─ index.sqlite               # 文档索引 + 全文检索
   └─ journal/                   # 写前日志（崩溃恢复）
```

交互：双击重命名（`F2`）、右键菜单（新建/删除/复制路径/在文件中查找）、拖拽移动、
模糊搜索（`Ctrl+P`，`fuse.js`）、`.mdoc` 与文件夹都可被搜索。

## 自动保存与版本

1. 编辑 → 800 ms debounce → 写 `.mdoc.tmp` → `fsync` → rename（原子）；
2. 写之前先写 `journal/<doc>.json`（含旧内容摘要），成功后删除；
3. 启动时发现残留 journal → 提示「上次退出时未保存，恢复？」；
4. 每次保存追加一行 `doc_versions`（内容 sha256 + 大小 + 时间，保留 50 个版本）；
5. 版本面板可看 diff（`diff-match-patch`）并回滚。

## 搜索

- SQLite FTS5 索引：文档正文（TipTap JSON 抽纯文本）、命令、设备名；
- 前端 `Ctrl+Shift+F` 面板：结果按文档分组，点条目跳到块（`scrollIntoView` + 高亮）。

## 热键

| 键 | 动作 |
| --- | --- |
| `Ctrl+Shift+R` | 发送暂存区（全部） |
| `Ctrl+Shift+E` | 发送「只看过、未发送」 |
| `Ctrl+Shift+D` | 丢弃暂存区（二次确认） |
| `Ctrl+Z` | 撤回最近一次插入（不动设备） |
| `Ctrl+P` | 快速打开文档 |
| `Ctrl+Shift+F` | 全文搜索 |
