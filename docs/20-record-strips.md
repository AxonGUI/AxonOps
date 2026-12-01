# 20 · 记录条与记录缓存站

> 状态：设计定稿（v0.1.16 起实现）
> 关系：`06-record.md` 讲记录页面与暂存区；本篇讲**给所有功能用的记录接入接口**。实现后 `06` 的暂存区并入这里（暂存区 = 记录缓存站的一个视图）。

## 一句话

任何功能把「一段要贴进记录的内容」交给记录模块，记录模块把它放进窗口② 右侧的**记录缓存站**；用户点一下就把这段内容插进当前记录的光标位置。

## 三个概念

| 名字 | 含义 | 字段 |
| --- | --- | --- |
| **记录条 Strip** | 一条待插入的内容 | `id`、`feature`（功能名）、`cache_id`（缓存 id）、`title`、`json`（TipTap JSON 片段）、`created`、`updated`、`seq` |
| **记录组 StripGroup** | 同一个 `(feature, cache_id)` 的多条 | `feature`、`cache_id`、`strips[]`（新在前）、`updated`、`seq` |
| **记录缓存站 StripRack** | 侧栏里所有组的容器 | `groups[]`（按 `seq` 倒序）、`trash[]`（回收站） |

- `seq` 是单调递增整数（模块内自增，落库时持久化）。**新传入的一条、刚更新过的一组永远排在侧栏最上面**——靠 `seq` 重排，不靠时间戳（同秒内也稳定）。
- `feature` 是**稳定标识**，不是给人看的文案（`"terminal"` / `"transfer"` / `"run"` / `"toolbox.scan"`）；`title` 才是显示名。

## 接口（Python 侧，权威）

```python
# axonops/record/strips.py
def push_strip(feature: str, cache_id: str, json: dict[str, Any], title: str = "") -> dict[str, Any]
def list_strips() -> dict[str, Any]          # {"groups": [...], "trash_count": n}
def insert_strip(strip_id: str) -> dict[str, Any]   # 供 MCP/插件调用：标记已插入（真正插入在页面里）
def clear_strips() -> dict[str, Any]         # 全部移入回收站
def restore_trash(entry_id: str) -> dict[str, Any]
def purge_trash() -> int                     # 删除超过 3 天的回收站条目
```

约束：

- `json` 必须是**合法的 TipTap 片段**（`{"type": "doc", "content": [...]}` 或单个节点）。校验失败抛 `StripError`（错误码 `STRIP_INVALID`），不静默丢。
- 容量：全局最多 **2000 条**、每组最多 **500 条**，超出删最旧（回收站不接这些自动淘汰）。
- 落库：`<data>/record_strips.json`（原子写，`{"v":1,"seq":n,"groups":[...],"trash":[...]}`）；启动加载，损坏则备份为 `.bad` 并重建空站。
- 广播：每次变更 `dispatch_js_event(web_name("record"), "record:strips", [rack_summary])`；`rack_summary` 只带 id/feature/cache_id/title/seq/updated 与条数（不带 `json`，避免每次广播搬大对象）；单条内容用 `record.strip.get(strip_id)` 取。
- 回收站：`clear_strips()` 把每个组整体移入 `trash`（带 `cleared_at`）；`purge_trash()` 删除 `cleared_at < now - 3d`；**启动时先 purge 一次**。

## 接口（JS 侧，给页面内功能用）

```ts
// web/src/record/strips.ts
AxonOps.record.pushStrip({ feature, cacheId, json, title? }): Promise<{groupId: string; stripId: string}>
AxonOps.record.insert(groupId: string, stripId?: string): Promise<void>  // 省略 stripId = 整组按序插入
AxonOps.record.clear(): Promise<void>
AxonOps.record.subscribe(fn: (rack: RackSummary) => void): () => void
```

页面内功能（终端、传输、扫描）直接调 `AxonOps.record.pushStrip`；跨窗口的功能（窗口① 往窗口② 塞）也调同一个函数——它内部走 `record.push_strip` 控制器，由 Python 落库并广播，两个窗口看到同一份数据。

## 窗口② 右侧栏的行为

```
记录缓存站                       [清空]
┌────────────────────────────────────────┐
│ ▸ 终端 · db-01            12 条   [插入]│  ← 记录组（折叠）
│   ▾ 终端 · db-01          12 条   [插入]│  ← 展开后
│      第 12 段  14:32            [插入] │
│      第 11 段  14:29            [插入] │
│ ▸ 传输 · upload-7          1 条   [插入]│
│   扫描 · 10.0.0.0/24       1 条   [插入]│
└────────────────────────────────────────┘
```

- 组头：`feature · cache_id`、条数、更新时间、「插入」（整组按序插入）。单条：`title` 或前 40 字摘要、时间、「插入」。
- 组头点击展开/折叠（`collapse`），展开状态记在 `localStorage`（不落库）。
- 新条/更新的组跳到顶部并高亮 1.5s（`.strip-flash`）。
- 「清空」二次确认 → `clear()` → 回收站；状态栏「回收站 · N」可点开面板 `rec.trash`（恢复单组/整组、显示剩余保留时间）。
- 空态：`还没有记录条。在终端里选中文本按 Ctrl+Shift+R，或让脚本运行完成。`

## 插入语义

- 插入到**当前记录文档的光标处**：`editor.chain().focus().insertContent(json).run()`。
- 插入是有序的：整组插入按 `seq` 从旧到新拼成一个 `content` 数组一次插入（不逐条 `insertContent`，避免 12 次事务 12 次重排）。
- 插入后该条标 `inserted_at`，侧栏显示「已插入」灰标但**不删除**（同一段可能要贴两次）。
- 当前没有打开的记录文档时：`insert` 拒绝并提示「先打开或新建一条记录」（不自动建文档，避免误建）。

## 接入示例

**终端**（一直聚合）：

```python
# 窗口① 选中文本后
record.push_strip("terminal", session_name, tiptap_text_block(selected_text), title=f"{session_name} 选段")
```

**脚本运行**（一次运行一条，`cache_id` = 脚本名，于是同一脚本的多次运行聚合成一组）：

```python
record.push_strip("run", script_name, tiptap_run_summary(run), title=f"{script_name} · {state}")
```

**传输**：`push_strip("transfer", f"{src}->{dst}", summary)` —— 每条传输自成一组。

## 与 DSH / MCP 的关系

`push_strip` 同时是一个工具（`record_push_strip`，见 `21-dsh-plugin.md`）：AI 可以把「把刚才那段输出贴到记录里」变成一次工具调用；危险等级 `write`，走确认门（在窗口② 弹「插入到记录？」）。

## 验收（`tools/accept_record_strips.py`，Linux）

1. `push_strip("terminal", "s1", block("A"))` ×3 → 侧栏出现 **1 组 3 条**，组在顶部。
2. `push_strip("terminal", "s1", block("D"))` → 组更新到 `4 条` 并回到顶部（先塞别的组验证置顶）。
3. 点单条「插入」→ 记录文档 HTML 含该文本；点组「插入」→ 4 段按序出现。
4. `clear()` → 侧栏空、回收站 4 条；`restore_trash` → 组回来且 `seq` 重排。
5. 把 `cleared_at` 改成 4 天前 → 重启后 `purge_trash` 清掉（回收站 0）。
6. 传非法 json → `STRIP_INVALID`，侧栏不变。
