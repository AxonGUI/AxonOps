<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from "vue";
import { listPanels, getPanel, PANELS_CHANGED } from "../pluginPanels";

const visible = ref(false);
const activeId = ref("");
const tabs = ref<{ id: string; title: string }[]>([]);
const body = ref<HTMLElement | null>(null);
let cleanup: void | (() => void);

function refresh(): void {
  tabs.value = listPanels();
  if (!tabs.value.some((t) => t.id === activeId.value)) {
    activeId.value = tabs.value[0]?.id ?? "";
  }
}

async function mountActive(): Promise<void> {
  if (typeof cleanup === "function") cleanup();
  cleanup = undefined;
  // v-if 刚变 true 时容器还没进 DOM：必须等这一拍，再取 body
  await nextTick();
  const el = body.value;
  if (!el) return;
  el.replaceChildren();
  const def = getPanel(activeId.value);
  if (!def) return;
  try {
    const result = def.mount(el);
    if (typeof result === "function") cleanup = result;
  } catch (err) {
    // 插件自己的面板崩了，只影响这个容器——不把宿主的界面拖下去
    el.textContent = `插件面板出错：${String(err)}`;
  }
}

function select(id: string): void {
  activeId.value = id;
  void mountActive();
}

function show(panelId?: string): void {
  refresh();
  if (panelId && tabs.value.some((t) => t.id === panelId)) activeId.value = panelId;
  visible.value = tabs.value.length > 0;
  void mountActive();
}

function hide(): void {
  visible.value = false;
  if (typeof cleanup === "function") cleanup();
  cleanup = undefined;
}

window.addEventListener(PANELS_CHANGED, refresh);
onBeforeUnmount(() => {
  window.removeEventListener(PANELS_CHANGED, refresh);
  if (typeof cleanup === "function") cleanup();
});

defineExpose({ show, hide });
</script>

<template>
  <aside v-if="visible" class="panel-dock" data-testid="plugin-panel-dock">
    <header class="panel-head">
      <nav class="panel-tabs">
        <button
          v-for="t in tabs"
          :key="t.id"
          class="panel-tab"
          :class="{ on: t.id === activeId }"
          :data-testid="`panel-tab-${t.id}`"
          @click="select(t.id)"
        >
          {{ t.title }}
        </button>
      </nav>
      <button class="ghost" data-testid="panel-close" @click="hide()">收起</button>
    </header>
    <div ref="body" class="panel-body" :data-panel="activeId" data-testid="panel-body" />
  </aside>
</template>

<style scoped>
.panel-dock {
  width: 320px; display: flex; flex-direction: column;
  border-left: 1px solid var(--line); background: var(--bg-2); min-height: 0;
}
.panel-head {
  display: flex; align-items: center; gap: 6px;
  padding: 6px 8px; border-bottom: 1px solid var(--line);
}
.panel-tabs { display: flex; gap: 4px; overflow-x: auto; flex: 1 }
.panel-tab {
  border: 1px solid var(--line); background: transparent; color: var(--fg-2);
  font-size: 12px; padding: 2px 8px; border-radius: 4px; cursor: pointer; white-space: nowrap;
}
.panel-tab.on { border-color: var(--accent); color: var(--fg); }
.panel-body { flex: 1; overflow: auto; padding: 10px; min-height: 0 }
</style>
