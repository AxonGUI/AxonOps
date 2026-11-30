# 05 自动化（pytest 脚本）

## 为什么不自己发明脚本格式

用户已经在用 pytest；设备知识、断言方式、fixture 生态都在那。我们要做的是：

1. 让 pytest 脚本能**拿到会话**（不用自己连）；
2. 让参数能从界面表单传进去；
3. 让运行结果（结构化）回来进记录页。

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
    days = parse_uptime_days(out)            # 用户自己的解析
    assert days >= min_days, f"运行 {days} 天 < {min_days}"
    if expect_model:
        assert expect_model in out
```

- `device` 是内置 fixture：由运行器注入，返回绑定到目标设备的会话对象；
- `params` 是 schema（子集 of JSON Schema），界面据此生成表单；
- 一个脚本可以有多台设备参数化：`@pytest.mark.parametrize("device", DEVICES, indirect=True)`。

### 运行器

```python
class RunSpec:
    script: str          # automation/test_*.py
    devices: list[str]   # 设备 id 列表 → 每个设备一份 session，由 fixture 取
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

- 运行开始时，往暂存区推一条 `test-run/started`（用户在记录页按发送才会出现）；
- 结束后推 `test-run/finished`（含通过/失败数、耗时、失败摘要）；
- 用户在结果表点某一行「插入」→ 推 `test-run/case`，带该用例的命令与输出。

## 快捷命令（不是脚本，但同源）

常用命令片段（`display interface brief`）支持：

- 变量：`{{device.host}}`、`{{user}}`、上次输入的历史；
- 广播：选中多个会话同时发送（危险操作二次确认）；
- 也走 `RecordHub`，所以在记录里与手敲的命令没有区别。
