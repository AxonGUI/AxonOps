/**
 * 插件的「块渲染器」注册表（M3 的 Web 侧扩展点）。
 *
 * 插件不能直接改 TipTap 的节点定义（那要打进构建），所以给它一个更小的口子：
 * 按 kind 注册一个「装饰函数」，记录页渲染每个块时把块的外壳交给它。
 * 装饰函数只允许改外壳（加标题栏、徽标、折叠按钮），**不能碰 `pre` 里的正文**——
 * 正文是 ProseMirror 管的，插件往里塞节点会在下一次输入时被抹掉。
 */

export type RichBlockContext = {
  /** 块类型：command / output / transfer / note / test，或插件自己的 kind */
  kind: string;
  /** 块的纯文本（只读） */
  text: string;
  /** 外壳容器（可以往里加标题栏等） */
  el: HTMLElement;
  /** 标题栏（已经建好、默认空，装饰函数往这里放东西最省事） */
  head: HTMLElement;
};

export type RichBlockRenderer = (ctx: RichBlockContext) => void;

const registry = new Map<string, RichBlockRenderer>();

export function registerRichBlock(kind: string, renderer: RichBlockRenderer): void {
  registry.set(kind, renderer);
  // 已经渲染出来的块要重新装饰一遍，否则装了插件也要等下次重开记录
  window.dispatchEvent(new CustomEvent("axonops:richblocks-changed"));
}

export function unregisterRichBlock(kind: string): void {
  registry.delete(kind);
  window.dispatchEvent(new CustomEvent("axonops:richblocks-changed"));
}

export function getRichBlockRenderer(kind: string): RichBlockRenderer | undefined {
  return registry.get(kind);
}

export function listRichBlocks(): string[] {
  return [...registry.keys()];
}

/** 把注册表挂到 window 上：插件脚本以 `new Function(src)` 方式执行，只能拿到全局。 */
export function installRichBlocksBridge(): void {
  const w = window as unknown as Record<string, unknown>;
  w.AxonOps = {
    ...(w.AxonOps as Record<string, unknown> | undefined),
    registerRichBlock,
    unregisterRichBlock,
    listRichBlocks,
  };
}
