# 07 插件规范

> 目标：加一个「华为流量配置面板 + 对应的记录块」，只写一个 Python 文件 + 一个前端文件 + 一个 manifest，
> **不改主程序一行代码**。
> 插件能力对 AI 的暴露方式见 [21 DSH 插件](21-dsh-plugin.md)。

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
    host.register_device_profile("huawei-vrp", HuaweiProfile())  # 提示符、编码、危险命令
    host.register_command("traffic.plan", plan_traffic)  # 命令面板可执行
    host.register_panel_data("traffic", collect_traffic)  # 面板拿数据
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

## 面板（`registerPanel`）

插件可以在界面右侧开**自己的面板**——容器归宿主，内容归插件：

```js
AxonOps.registerPanel({
  id: "hello",
  title: "示例面板",           // 页签标题
  mount(el) {                  // el 是给你的容器，DOM 随便建
    const box = document.createElement("div");
    box.textContent = "这块界面由插件绘制";
    el.append(box);
    return () => box.remove(); // 可选：页签切走/收起时清理
  },
});
```

规则：

- 宿主**不解析**面板内容，插件想渲染什么就渲染什么；插件抛错只影响它自己那个容器（宿主显示「插件面板出错：…」）。
- 没有插件注册面板时，状态栏不出现「插件面板」入口——不为空功能占位置。
- `unregisterPanel(id)` 可撤销；面板随插件启停，禁用插件后重启界面即不再出现。
- 面板是界面扩展，不参与记录/落盘：要留下内容请走「动作 + 记录」那条路。

## Web 渲染器（块的「长相」）

插件可以接管某类块的外观。清单里声明 `"entry": {"web": "renderer.js"}`，主程序在页面就绪后
把源码读出来执行（插件在用户数据目录，和打包后的 web 根不在一起，所以不走静态服务）。

```js
// renderer.js —— 只拿到外壳，正文仍归编辑器
AxonOps.registerRichBlock("traffic-policy", ({ head, el, text }) => {
  head.append(makeToolbar(el, text))   // 标题栏、徽标、折叠按钮都行
})
```

| 能给 | 不能给 |
| --- | --- |
| `head`：块上方的标题栏（没有子元素就自动隐藏） | 改 `pre` 里的正文（正文是编辑器的 `contentDOM`） |
| `el`：外壳（`div.axon-block-wrap`），可以加 class / 属性 | 拦截键盘、拖拽、选区 |
| `text`：当前正文纯文本（每次更新会重新调一次） | 同步读数据库、直接发消息 |

- 限制：单个 `renderer.js` ≤ 256 KB；只读插件目录内的文件（`entry.web` 指到目录外直接忽略）。
- 异常隔离：渲染函数抛错时只在标题栏显示一行「渲染器出错：…」，正文照常可读、记录页不受影响。
- 卸载/停用后：块仍是 `pre[data-kind]`，标题栏消失，**数据不丢**（没有把内容序列化成插件的私有格式）。
- 现状（v0.1.14）：三条扩展点都已落地——Python 动作、Web 渲染器（`registerRichBlock`）、插件面板（`registerPanel`，挂在窗口② 右侧 dock）；验收 `accept_plugin_renderer.py` / `accept_plugin_panel.py`。
- 示例：`examples/plugins/pretty-note/`（给 `note` 块加「笔记」徽标），验收 `tools/accept_plugin_renderer.py`。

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
