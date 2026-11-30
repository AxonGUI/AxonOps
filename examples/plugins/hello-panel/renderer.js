// 插件自己开一个面板：宿主只给容器，DOM 与内容全归插件。
AxonOps.registerPanel({
  id: "hello",
  title: "示例面板",
  mount(el) {
    const box = document.createElement("div");
    box.setAttribute("data-testid", "hello-panel-body");
    box.textContent = "这个面板由插件 hello-panel 自己绘制";
    el.append(box);
    return () => box.remove();
  },
});
