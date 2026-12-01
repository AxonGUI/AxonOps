# 06 记录页与传送插件

> 需求原话：「不是自动记录，而是右侧点击按钮或快捷键，将还没有发送的操作记录发过来」。
> 这一条决定了整个设计：**采集是自动的，入文档是手动的**。
> 记录条接入接口（所有功能往记录里送内容）见 [20 记录条与记录缓存站](20-record-strips.md)。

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
    ALL = "all"  # 暂存区全部
    UNSEEN = "unseen"  # 只看过页面但没发送的
    SELECTED = "selected"  # 用户在暂存列表里勾的
```

### 采集适配器（每个功能一个）

```python
@host.record_adapter("terminal")
class TerminalAdapter:
    def attach(self, hub: RecordHub, sessions: SessionHub) -> None:
        sessions.on_command(self._on_command)  # 用户回车
        sessions.on_output(self._on_output)  # 设备返回（按块聚合）

    def _on_command(self, session, line: str) -> None:
        hub.emit(OperationEvent(kind="command", origin=session.origin, payload={"text": line}))

    def _on_output(self, session, chunk: str) -> None:
        hub.merge_into_last_output(session.id, chunk)  # 合并到上一条 command 的输出里
```

内建适配器：`terminal`（命令/输出）、`transfer`（SFTP）、`automation`（测试）、
`toolbox`（探测）、`ai`（AI 动作）、`notes`（用户手动）。**没有适配器的功能不允许上线**——
这条写进插件评审清单。

### 合并规则

- 同一会话、同一条命令之后 800 ms 内的输出，合并进同一个事件（避免每个字符一条）；
- 提示符出现（正则来自设备档案）即认为输出结束；
- 超过 32 KB 截断并标记「已截断，完整输出在 run 日志」。

## 记录工作区（IDE 布局）

记录页不是「预览器」，是**一个完整的编辑工作区**——和 VSCode 一样，左边文件树、中间标签页、
右边面板、底下抽屉：

```
┌ 文件树 ─────────┬ 标签页 ────────────────────────────────────────┬ 传送插件 ───┐
│ 2026-11/        │ [huawei-核心-变更.mdoc ×] [巡检模板.mdoc ×]   │ 待发送 3 条 │
│  huawei-核心…   │ ┌ 面包屑：2026-11 / huawei-核心-变更.mdoc ──┐ │ ▸ 命令      │
│  assets/        │ │                                         │ │ ▸ 传输      │
│ 巡检模板.mdoc   │ │  所见即所得 / 源码（双视图，可分栏）    │ │ ▸ 测试结果  │
│ README.mdoc     │ │                                         │ │ [发送到光标] │
│                 ├─┴─────────────────────────────────────────┤ └─────────────┘
│ ＋ 新建          │ 大纲 · 搜索 · 问题（断链附件）· 版本       │
└─────────────────┴──────────────────────────────────────────┴───────────────┘
状态栏：字数 · 光标位置 · 已保存 · 暂存 N 条
```

区域职责：

| 区域 | 能力 |
| --- | --- |
| 左：文件树 | 新建/重命名（`F2`）/删除/拖拽移动/`Ctrl+P` 模糊跳转；`.mdoc`、`.md`、`assets/` 都可见 |
| 中：标签页 | 多文档并行；拖出成窗口；`Ctrl+W` 关闭；改动未保存有圆点 |
| 中：编辑器 | **双视图**：所见即所得（默认）⇄ 源码；可左右分栏同步滚动 |
| 右：传送插件 | 待发送队列 + 拖拽/双击/快捷键把一条操作送到**光标位置** |
| 底：抽屉 | 大纲、全局搜索（`Ctrl+Shift+F`）、问题（缺附件/坏指令）、版本历史 |
| 状态栏 | 字数、光标行列、保存状态、暂存条数、当前视图模式 |

### 编辑动作（这是「IDE」而不是「阅读器」的关键）

| 动作 | 做法 |
| --- | --- |
| 自由写作 | 直接打字；Markdown 快捷输入（`#` 标题、`- ` 列表、` ``` ` 代码块、`>` 引用、表格） |
| 插入块 | `/` 唤起块菜单；或从右侧面板拖入；或 `Ctrl+Shift+R` 发送暂存到光标 |
| 编辑块内文本 | 块本身可**解锁**成可编辑文本（命令可改、输出可裁剪），锁定则防误改 |
| 调整结构 | 块可折叠/拖动排序/复制/删除；标题折叠；大纲跳转 |
| 附件 | 粘贴截图自动落 `assets/` 并插入图片节点；拖文件进来插附件 |
| 查找替换 | `Ctrl+F` 当前文档、`Ctrl+Shift+F` 全工作区（FTS5）；支持正则 |
| 版本 | 每次保存落版本；版本面板看 diff、可回滚、可另存 |
| 命令面板 | `Ctrl+Shift+P`：新建文档、切换视图、插入块、运行脚本、导出 |

## 存储格式：源文本是真身

`.mdoc` 不是 JSON，而是 **Markdown + `:::` 指令块**（MyST / VitePress 同款写法）。
理由：JSON 不可手改、diff 全是噪音、外部编辑器打开没法读。文本格式让 **git diff 有意义**，
也让用户（和 AI）可以直接读写。

```markdown
# 核心交换机变更 2026-11-30

变更单号 CHG-2026-1130-07，窗口 22:00–23:00。

:::command{device="huawei-core-01" session="s-3f2a" ts="2026-11-30T22:04:11+08:00"}
display interface brief
---
ETH0/0/1   up    up    1G
:::

:::transfer{device="huawei-core-01" file="vrpcfg.zip" bytes=18234 sha256="9f2c…"}
:::

平时也可以直接写普通 Markdown：**加粗**、`行内代码`、列表、表格、图片。
```

- 指令块 = `:::kind{属性}` + 正文 + `:::`；`kind` 对应 OperationEvent 的 `kind`；
- 属性里放 `device/session/ts/id` 这类短元数据，长载荷放正文（命令、输出、表格）；
- 遇到**不认识的 kind**：原样保留整段文本（round-trip 不丢数据），渲染成「未知块」提示；
- 需要完整 JSON 时用 `:::raw{json=…}` 兜底；
- 空的 `:::` 块不合法 → 问题面板报出来，不静默吞掉。

**双视图是同一份文本的两个投影**：所见即所得用 TipTap 渲染指令块成卡片；源码视图直接编辑文本。
两边切换不丢内容——解析失败时退回源码视图并标记该段，不允许「加载失败就清空」。

## 块渲染（TipTap）

每个 `kind` 是一个自定义 Node，`nodeView` 用 Vue 组件：

```ts
// web/src/record/nodes/command.ts
export const CommandBlock = Node.create({
  name: "axonCommand",
  group: "block",
  atom: true,
  addAttributes: () => ({ attrs: { default: {} }, body: { default: "" } }),
  parseHTML: () => [{ tag: "div[data-axon-command]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", mergeAttributes(HTMLAttributes, { "data-axon-command": "" })],
  addNodeView: () => VueNodeViewRenderer(CommandBlockView),
})
```

序列化器把 Node 写回 `:::command{…}`，解析器把指令块读成 Node——**一对函数，双向可逆**，
并有 round-trip 测试（文本 → Node → 文本 必须逐字相同）。

**注册表**让插件加组件而不改核心：

```ts
ctx.registerRichBlock({
  kind: "traffic-panel-snapshot",
  component: TrafficSnapshot,     // Vue 组件
  toDirective: (event) => ({ kind: "traffic-panel-snapshot", attrs: {...}, body: event.payload }),
})
```

## 测试记录块（M4）

脚本跑完（`test:done`）不直接写文档，而是自动进**暂存区**、`kind="test"`：标题行「脚本 X：3/3 通过（done）」，失败用例附 `✗ nodeid` 与断言消息。人点「传送到记录」才落成 `data-kind="test"` 的块——和终端片段同一条流水线，理由也一样：不是所有运行结果都值得进文档。

## 文件树

目录 = 工作区里的普通文件夹，文档 = `.mdoc`（文本）+ `assets/` 附件：

```
workspace/
├─ 2026-11/
│  ├─ huawei-核心-变更.mdoc
│  └─ assets/01J9Z3….png
├─ 巡检模板.mdoc
└─ .axonops/
   ├─ index.sqlite        # 文档索引 + FTS5
   └─ journal/            # 写前日志（崩溃恢复）
```

## 自动保存与版本

1. 编辑 → 800 ms debounce → 写 `.mdoc.tmp` → `fsync` → rename（原子）；
2. 写之前先写 `journal/<doc>.json`（含旧内容摘要），成功后删除；
3. 启动时发现残留 journal → 提示「上次退出时未保存，恢复？」；
4. 每次保存追加一行 `doc_versions`（sha256 + 大小 + 时间，保留 50 个版本）；
5. 版本面板看 diff（`diff-match-patch`）→ 回滚 / 另存为。

## 外部修改与大文档

- 打开中的文档被外部改（mtime/sha 变化）→ 提示「重新加载 / 保留我的（另存副本）/ 合并」；
- 外部删除 → 保留内存内容并另存新文件，不直接丢弃；
- **大文档**（> 2 MB 或 > 2000 块）：虚拟滚动只渲染视口；源码视图按 500 行分片高亮；
  保存仍整体原子写，不做增量补丁；
- 孤儿附件：`assets/` 里无人引用的文件在「问题」面板提示，可一键清理（默认不自动删）。

## 搜索

- SQLite FTS5 索引：正文抽纯文本、指令块属性（设备名、命令）、标签；
- `Ctrl+Shift+F`：结果按文档分组，点条目跳到块并高亮；
- 支持 `device:huawei-core-01`、`kind:command`、`tag:config` 这类过滤词。

## 热键

| 键 | 动作 |
| --- | --- |
| `Ctrl+Shift+R` | 发送暂存区到光标 |
| `Ctrl+Shift+E` | 发送「只看过、未发送」 |
| `Ctrl+Shift+D` | 丢弃暂存区（二次确认） |
| `Ctrl+Shift+M` | 切换 所见即所得 / 源码 |
| `Ctrl+Shift+P` | 命令面板 |
| `Ctrl+P` | 快速打开文档 |
| `Ctrl+Shift+F` | 全工作区搜索 |
| `/` | 块菜单（行首） |
