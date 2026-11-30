// 插件的 Web 渲染器：只拿到「外壳」，正文仍由编辑器掌握。
// 能做的事：加标题栏、徽标、折叠按钮；不能做的事：改 pre 里的内容。
AxonOps.registerRichBlock("note", ({ head }) => {
  const badge = document.createElement("span");
  badge.className = "axon-badge";
  badge.textContent = "笔记";
  badge.dataset.plugin = "pretty-note";
  head.append(badge);
});
