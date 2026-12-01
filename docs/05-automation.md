# 05 自动化（pytest 脚本）

## 为什么不自己发明脚本格式

用户已经在用 pytest；设备知识、断言方式、fixture 生态都在那。我们要做的是：

1. 让 pytest 脚本能**拿到会话**（不用自己连）；
2. 让参数能从界面表单传进去；
3. 让运行结果（结构化）回来进记录页。

## 第一片实现（M4）

- 脚本目录：`<状态目录>/scripts/*.py`，工作台「脚本」页列出并可直接编辑；
- 运行：子进程 `python -m pytest <脚本> --capture=tee-sys --json-report`，参数走 `AXONOPS_PARAMS`（JSON）；
- `axonops.testkit`：`params()` 取参数、`device(conn_id)` 是上下文管理器（自动关连接）；
- 结果：`state ∈ running|done|failed|cancelled|error`、逐用例 `nodeid/outcome/duration/message`、`cancel()` 杀进程树（Windows 用 `taskkill /T /F`）；
- 示例：`examples/scripts/health.py`。

## 界面上放在哪（窗口②：记录 & 脚本）

自动化是「可执行的文档」，编辑体验得像 IDE，所以它和记录页放同一个窗口（窗口②），
而不放在设备窗口：窗口① 的屏幕会被终端吃掉，塞不下编辑器。分工是——窗口② 负责**写与跑**，
窗口① 只显示一条「N 个运行中」的状态提示。

- **左栏第二视图「自动化」**：`automation/` 目录树（与记录文件树并列切换），新建/重命名/删除、
  按标签过滤；双击打开为中间区的**脚本标签页**。
- **中间区标签页**（与记录标签并列）：上半 `CodeMirror 6`（Python 语法、行号、折叠、保存即写盘）、
  右上「大纲」（用例/参数）、下半「运行面板」。
- **运行面板**：目标设备多选（设备库/当前会话）、参数表单（从 `pytest.mark.axon.params` 生成）、
  ▶ 运行 / ■ 取消、实时日志（等宽、可搜索、stderr 红色）、结果表（用例 × 设备 的矩阵）。
- **运行中心（抽屉）**：底部状态栏常驻「N 个运行中」，点开是全局运行列表（排队/运行/完成/失败），
  可取消、可跳转到对应脚本页；关掉脚本页不影响运行（运行在 Python 侧）。
- **记录页只做接收**：`test-run/started|finished|case` 三种事件进暂存区，用户在结果表点「插入」
  才落到文档；记录视图里不出现编辑器、不出现运行按钮。
- **跨窗口**：运行状态广播给三个窗口，但只有窗口② 渲染运行中心；窗口① 只在底部显示计数。

```
┌ 左栏 ────────┬ 中间区（标签页） ────────────────────────────┐
│ 设备          │ [会话: core-1] [test_uptime.py] [+]          │
│ 自动化 ●      │ ┌ CodeMirror ─────────────────────────────┐  │
│  ├ tests/     │ │ def test_uptime(device, min_days): …    │  │
│  │  └ uptime  │ └─────────────────────────────────────────┘  │
│  └ lib/       │ ┌ 运行面板 ───────────────────────────────┐  │
│               │ │ 设备: [core-1][core-2]  参数: 30        │  │
│               │ │ ▶运行 ■取消   日志…                     │  │
│               │ │ 结果: core-1 PASS  core-2 FAIL(days=7)  │  │
│               │ └─────────────────────────────────────────┘  │
├───────────────┴──────────────────────────────────────────────┤
│ 状态栏：2 个运行中 · 1 个失败        [运行中心 ▲]              │
└──────────────────────────────────────────────────────────────┘
```

## 脚本契约

脚本放在工作区的 `automation/` 目录，就是普通 pytest 文件：

```python
# automation/test_huawei_uptime.py
import pytest

pytestmark = pytest.mark.axon(
    title="检查设备运行时长",
    params={
        "min_days": {"type": "integer", "default": 30, "title": "最少运行天数"},
        "expect_model": {"type": "string", "title": "期望型号（可选）"},
    },
)


def test_uptime(device, min_days, expect_model):
    out = device.run("display version")
    days = parse_uptime_days(out)  # 用户自己的解析
    assert days >= min_days, f"运行 {days} 天 < {min_days}"
    if expect_model:
        assert expect_model in out
```

- `device` 是内置 fixture：由运行器注入，返回绑定到目标设备的会话对象；
- `params` 是 schema（子集 of JSON Schema），界面据此生成表单；
- 一个脚本可以有多台设备参数化：`@pytest.mark.parametrize("device", DEVICES, indirect=True)`；
- 跨设备协作用角色：`@pytest.mark.axon(roles={"A": "sw-core-01", "B": "sw-core-02"})`，
  fixture 注入 `devices: dict[str, Device]`（脚本里 `devices["A"].run(...)`）。

### 运行器

```python
class RunSpec:
    script: str  # automation/test_*.py
    devices: list[str]  # 设备 id 列表 → 每个设备一份 session，由 fixture 取
    params: dict
    timeout_s: int = 600
```

执行方式：**子进程** `python -m pytest automation/test_x.py --json-report --json-report-file=-`
（插件 `pytest-json-report`），而不是 `pytest.main()`——原因：可取消（kill）、可隔离崩溃、
不会污染宿主进程的 import 状态。

- 实时日志：`-s` + 逐行读 stdout，推给前端（节流 50 ms）；
- 取消：`process.terminate()` → 3 s 后 `kill()`；
- 结果：json-report 的 `tests[]` + 我们追加的 `device` 维度；
- 退出码与报告不一致时（报错在 collection 阶段），单独显示「收集失败」。

### 结果怎么回

| 产物 | 存放 |
| --- | --- |
| 逐用例结果 | SQLite `runs` / `run_cases` 表 |
| 原始 stdout | 文件 `runs/<run_id>/stdout.log` |
| 失败用例的会话输出 | 记录事件（可一键插入文档） |
| 汇总 | 前端结果表 + 「插入记录」按钮 |

### 与记录页的关系

记录页是可自由编辑的 IDE；脚本结果通过**暂存区**（传送插件）进入文档，不直接改文档：

- 运行开始时推 `test-run/started`；结束后推 `test-run/finished`（通过/失败数、耗时、失败摘要）；
- 结果表某一行「插入」→ 推 `test-run/case`（命令 + 输出 + 断言）；
- 文档侧由用户决定：`Ctrl+Shift+R` 发送到光标、拖进文档、或直接丢弃；
- 已经插入的块可以解锁成文本再改（比如补一句「这条失败是预期内的」），不会被下次运行覆盖。

## 快捷命令（不是脚本，但同源）

常用命令片段（`display interface brief`）支持：

- 变量：`{{device.host}}`、`{{user}}`、上次输入的历史；
- 广播：选中多个会话同时发送（危险操作二次确认）；
- 也走 `RecordHub`，所以在记录里与手敲的命令没有区别。

### 运行中心

底部状态栏的「运行中心 · N 个运行中」打开窗口② 的右侧抽屉；窗口① 只显示计数，不抢终端的位置。
抽屉里是**正在跑/排队**的条目加**最近历史**，每条显示脚本名、状态、耗时、用例通过/失败数，
排队与运行中的可以取消。

- 历史只存摘要（`${state}/runs.json`，最近 200 条，原子写），完整日志留在记录页；
- 取消「正在跑」的运行会把状态记成 `cancelled` 而不是 `failed`——否则运行中心里
  一屏红色 FAILED，分不清是脚本错还是人按了取消；
- 取消「还在排队」的运行直接从队列摘掉并记账，不用等它开跑。

验收：`tools/accept_run_center.py` 起一个 sleep 6 秒的真 pytest 子进程，断言
「出现在历史里 → 抽屉能打开并显示脚本名 → 取消后状态是 cancelled → 摘要已落盘」。

