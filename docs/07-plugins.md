# 07 插件规范

> 目标：加一个「华为流量配置面板 + 对应的记录块」，只写一个 Python 文件 + 一个前端文件 + 一个 manifest，
> **不改主程序一行代码**。

## 插件是什么

一个目录：

```
plugins/huawei-traffic/
├─ plugin.json          # 唯一入口：声明贡献了什么
├─ backend.py           # Python 侧：命令、解析、面板数据、记录块声明
├─ web.js              # 前端侧：面板组件、记录块组件（ESM，构建产物或源码）
└─ README.md
```

`plugin.json`：

```jsonc
{
  "id": "huawei-traffic",
  "name": "华为流量配置",
  "version": "1.0.0",
  "apiVersion": "1",
  "permissions": ["session.read", "session.write", "record.emit", "storage.local", "ui.panel"],
  "contributes": {
    "deviceProfiles": ["huawei-vrp"],
    "panels": [{ "id": "traffic", "title": "流量配置", "entry": "web.js#TrafficPanel" }],
    "commands": [{ "id": "traffic.apply", "title": "应用流量策略" }],
    "richKinds": [{ "kind": "traffic-policy", "title": "流量策略变更", "entry": "web.js#TrafficBlock" }],
    "aiTools": [{ "id": "traffic.plan", "title": "生成流量策略草案", "danger": false }]
  }
}
```

## 后端 API（`axonops.plugin_api`）

```python
def activate(host: PluginHost) -> None:
    host.register_device_profile("huawei-vrp", HuaweiProfile())      # 提示符、编码、危险命令
    host.register_command("traffic.plan", plan_traffic)              # 命令面板可执行
    host.register_panel_data("traffic", collect_traffic)             # 面板拿数据
    host.register_ai_tool("traffic.plan", schema=PlanIn, handler=plan_traffic, danger=False)
    host.register_rich_kind("traffic-policy", title="流量策略变更")
```

`host` 暴露的能力（按权限裁剪）：

| 方法 | 权限 | 说明 |
| --- | --- | --- |
| `sessions.get(id)` / `sessions.list()` | `session.read` | 拿会话，`await session.run("display ...")` |
| `sessions.write(id, data)` | `session.write` | 写终端（AI/面板用） |
| `record.emit(event)` | `record.emit` | 推操作事件（自动进暂存区） |
| `storage.get/set(key)` | `storage.local` | 插件私有 KV（SQLite 表 `plugin_state`） |
| `credentials.get(ref)` | `credentials.read` | 取钥匙串里的凭证（只给引用，不给明文日志） |
| `ui.notify(...)` | `ui.panel` | 提示条 / toast |

**禁止**：插件直接 `import` 主程序内部模块（只能 import `axonops.plugin_api`），
直接开 socket 监听，或自行写文档文件。违反时插件加载器会拒绝激活并在界面报错。

## 前端 API

```js
// web.js
export function activate(ctx) {
  ctx.registerPanel({
    id: "traffic",
    mount(el, api) { /* Vue 组件或原生 DOM */ },
  })
  ctx.registerRichBlock({
    kind: "traffic-policy",
    component: TrafficBlock,          // 接收 { event, editable }
  })
  ctx.commands.register("traffic.apply", async () => { ... })
  ctx.on("session:switch", (id) => { ... })
}
```

`ctx` 是唯一的门面：`registerPanel / registerRichBlock / commands / on / toast / openExternal`。

## 生命周期与兼容

| 阶段 | 做什么 |
| --- | --- |
| 扫描 | 读 `plugin.json`，校验 `apiVersion` 与权限名 |
| 加载 | 在独立模块命名空间里 import `backend.py`（`importlib`，失败不影响主程序） |
| 激活 | `activate(host)`；前端在页面 ready 后 `activate(ctx)` |
| 停用 | `deactivate()`；注销所有注册项（按插件 id 反查） |
| 升级 | 插件记录自己写入过的 `richKinds`；卸载后文档里的旧块降级为 JSON 块（不丢数据） |

- `apiVersion` 是整数；主程序支持 `1..N`，超出范围只警告不阻止（仍可加载，但界面标「未验证」）。
- 插件可以声明 `"requires": {"axonops": ">=0.3,<0.5"}`。

## 权限与安全

- 权限是**声明式**的，不弹权限对话框（个人工具，不要烦人），但会在插件页列出「这个插件能做什么」；
- `session.write` 的插件在记录里自动带「插件发起」标记（谁发的要能看出来）；
- AI 只读工具不需要确认，`danger: true` 的工具走确认门（08）。

**必须写清楚**：插件是**本机 Python 代码**，权限声明是纪律不是沙箱。所以：

| 面 | 策略 |
| --- | --- |
| 安装 | 只从本地目录装；首次启用弹一次「将运行本机代码」确认，并列出 manifest 声明的权限 |
| 来源 | manifest 带 `author` 与 `homepage`，界面显示，不隐藏 |
| 崩溃隔离 | 在宿主进程内跑；`activate()` 抛异常 → 记日志、禁用该插件、继续启动（`--safe-mode` 全禁） |
| 卸载 | 删目录 + 清 `plugin_state` 键 + 从 `plugins.enabled` 移除；不动用户文档 |
| 版本 | `api` 主版本不匹配拒绝加载；次版本向后兼容 |
| 更新 | 不做自动更新；插件目录可用 git 管理，升级由用户决定 |

## 完整示例：华为流量配置

**后端**（`backend.py`）：

```python
from axonops.plugin_api import PluginHost

async def collect_traffic(host, device_id: str) -> dict:
    session = await host.sessions.open(device_id)
    out = await session.run("display interface | include rate")
    return {"raw": out, "rows": parse_rate(out)}

def plan_traffic(host, args: dict) -> dict:
    cmds = [
        f"interface {args['ifname']}",
        f" qos car cir {args['cir']}",
    ]
    return {"commands": cmds, "danger": True, "summary": "修改接口限速"}
```

**前端**（`web.js`）：一个表格 + 「生成命令」按钮；点应用时调用 `ctx.commands.run("traffic.plan")`，
主程序负责确认门，确认后写会话并把 `traffic-policy` 事件推进暂存区。

**结果**：这个插件贡献了 1 个面板、1 个命令、1 个 AI 工具、1 个记录块，主程序零改动。
