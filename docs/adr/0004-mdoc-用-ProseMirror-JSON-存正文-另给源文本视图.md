# 0004 .mdoc 用 ProseMirror JSON 存正文，另给源文本视图

背景：记录页要富文本 + 可嵌入自定义块，又要能 diff、能导出、能被人手改。

决定：`.mdoc` 存 TipTap/ProseMirror 的 JSON 文档 + 元数据；UI 提供“富文本 / 源文本”双视图。

理由：JSON 结构稳定、可逐块迁移；纯 Markdown 表达不了嵌入块（命令块/传输块/测试结果块）。

后果：需要自定义块的 schema 版本与迁移；导出 Markdown 要写 serializer。

何时重审：外部工具需要直接编辑（如 VSCode + 纯 Markdown），届时加导出/导入而不是换格式。
