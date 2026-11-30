/**
 * 插件面板注册表：插件在渲染进程里"开自己的面板"。
 *
 * 与 richBlock 的区别是**宿主与归属**：richBlock 是"替换某个块的画法"，
 * 块还在记录里；panel 是"这块界面归插件"，宿主只提供位置和容器。
 * 所以面板的 DOM 由插件自己建，宿主不解析插件内容（插件想渲染什么就渲染什么，
 * 出错也只影响它自己那个容器）。
 */
export type PanelMount = (el: HTMLElement) => void | (() => void);

export interface PanelDef {
  id: string;
  title: string;
  mount: PanelMount;
}

const panels = new Map<string, PanelDef>();

/** 面板集合变化的事件名：App 与 Dock 都监听它，避免两边各自维护一份列表。 */
export const PANELS_CHANGED = "axonops:panels-changed";

function notify(): void {
  window.dispatchEvent(new CustomEvent(PANELS_CHANGED));
}

export function registerPanel(def: PanelDef): void {
  if (!def.id || typeof def.mount !== "function") {
    throw new Error("registerPanel 需要 {id, title, mount(el)}");
  }
  panels.set(def.id, def);
  notify();
}

export function unregisterPanel(id: string): void {
  if (panels.delete(id)) notify();
}

export function getPanel(id: string): PanelDef | null {
  return panels.get(id) ?? null;
}

export function listPanels(): { id: string; title: string }[] {
  return [...panels.values()].map((p) => ({ id: p.id, title: p.title }));
}

export function installPluginPanelsBridge(): void {
  const w = window as unknown as Record<string, unknown>;
  w.AxonOps = {
    ...(w.AxonOps as Record<string, unknown> | undefined),
    registerPanel,
    unregisterPanel,
    listPanels,
  };
}
