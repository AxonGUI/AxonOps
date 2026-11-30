# 0005 插件 = manifest 声明 + Python/Web 双入口

背景：要求极高可扩展性，且插件作者不应改主程序。

决定：`plugin.json` 声明 contributes（protocols/panels/richBlocks/aiTools/commands），运行时加载 Python `activate(host)` 与 Web `activate(ctx)`。

理由：① 声明式让主程序只按 id 装配，不需要认识插件内部；② 一份 manifest 同时驱动 UI、记录渲染器、AI 工具；③ 与 VSCode 的扩展模型同构，作者上手快。

后果：插件是**任意 Python 代码**（首次启用必须提示）；API 要做版本兼容（`api: ^1`）。

何时重审：出现“沙箱插件”需求（第三方不可信插件），需要进程外插件宿主。
