<script setup lang="ts">
import { EditorContent, useEditor } from "@tiptap/vue-3";
import StarterKit from "@tiptap/starter-kit";
import { AxonBlock } from "../axonBlock";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { call, on } from "../axon";
import { clearStaged, staging, takeStaged } from "../staging";

type DocItem = { id: string; title: string; updated: string };
type PluginItem = {
  id: string;
  name: string;
  version: string;
  description: string;
  enabled: boolean;
  error: string;
};

const docs = ref<DocItem[]>([]);
const currentId = ref("");
const title = ref("");
const status = ref("未打开文档");
const saving = ref(false);
const plugins = ref<PluginItem[]>([]);
const actions = ref<Record<string, string[]>>({});
const actionResult = ref("");

async function loadActions() {
  const next: Record<string, string[]> = {};
  for (const item of plugins.value) {
    if (!item.enabled) continue;
    try {
      const list = await call<string[]>("plugin", "actions", [item.id]);
      next[item.id] = Array.isArray(list) ? list : [];
    } catch {
      next[item.id] = [];
    }
  }
  actions.value = next;
}

async function runAction(pluginId: string, action: string) {
  const result = await call<unknown>("plugin", "call", [pluginId, action, []]);
  actionResult.value = typeof result === "string" ? result : JSON.stringify(result);
}
const query = ref("");
const hits = ref<{ id: string; title: string; snippet: string }[]>([]);

const editor = useEditor({
  content: "<p></p>",
  extensions: [StarterKit, AxonBlock],
  onUpdate: () => schedule(),
});

let timer: number | undefined;
const dirty = computed(() => Boolean(currentId.value) && !saving.value);

/** FTS5 的 snippet 只允许 <mark>，其余标签一律剥掉再渲染。 */
function snippetHtml(text: string): string {
  return text.replace(/<(?!\/?mark>)[^>]*>/g, "");
}

function resetSearch() {
  query.value = "";
  hits.value = [];
}

async function runSearch() {
  const text = query.value.trim();
  if (!text) {
    hits.value = [];
    return;
  }
  const found = await call("doc", "search", [text]);
  hits.value = Array.isArray(found) ? found : [];
}

async function refreshPlugins() {
  const list = await call("plugin", "list", []);
  plugins.value = Array.isArray(list) ? (list as PluginItem[]) : [];
  await loadActions();
}

async function togglePlugin(item: PluginItem) {
  const result = await call("plugin", "set_enabled", [item.id, !item.enabled]);
  if (result && typeof result === "object" && "ok" in result && !(result as { ok: boolean }).ok) {
    item.error = String((result as { error?: string }).error || "启用失败");
    return;
  }
  await refreshPlugins();
}

async function refresh() {
  const list = (await call<DocItem[]>("doc", "list", [])) ?? [];
  docs.value = [...list];
}

function schedule() {
  if (!currentId.value) return;
  status.value = "未保存";
  window.clearTimeout(timer);
  timer = window.setTimeout(() => void flush(), 1200);
}

async function flush() {
  if (!currentId.value || !editor.value) return;
  saving.value = true;
  const html = editor.value.getHTML();
  const result = await call<{ ok: boolean; error?: string }>("doc", "save", [
    currentId.value,
    title.value,
    html,
  ]);
  saving.value = false;
  if (!result?.ok) {
    status.value = `保存失败：${result?.error ?? "未知错误"}`;
    return;
  }
  status.value = `已保存 ${new Date().toLocaleTimeString()}`;
  (window as unknown as Record<string, unknown>).__recordHtml = html;
  await refresh();
}

async function openDoc(id: string) {
  const result = await call<{ ok: boolean; id: string; title: string; html: string; error?: string }>(
    "doc",
    "open",
    [id],
  );
  if (!result?.ok) {
    status.value = `打开失败：${result?.error ?? "未知错误"}`;
    return;
  }
  currentId.value = result.id;
  title.value = result.title;
  editor.value?.commands.setContent(result.html || "<p></p>", { emitUpdate: false });
  status.value = "已打开";
  (window as unknown as Record<string, unknown>).__recordHtml = result.html;
}

async function createDoc() {
  const created = await call<{ ok: boolean; id: string; title: string }>("doc", "create", ["未命名记录"]);
  if (!created?.ok) return;
  await refresh();
  await openDoc(created.id);
}

async function removeDoc(id: string, event: MouseEvent) {
  event.stopPropagation();
  await call("doc", "delete", [id]);
  if (currentId.value === id) {
    currentId.value = "";
    title.value = "";
    editor.value?.commands.setContent("<p></p>", { emitUpdate: false });
    status.value = "未打开文档";
  }
  await refresh();
}

/** 传送：把暂存区里的片段按顺序插到光标处（代码块），然后清空暂存区。 */
function insertStaged() {
  if (!editor.value || !staging.items.length) return;
  editor.value
    .chain()
    .focus()
    .insertContent(
      staging.items.map((item) => ({
        type: "axonBlock",
        attrs: { kind: item.kind },
        content: item.text ? [{ type: "text", text: item.text }] : [],
      })),
    )
    .run();
  clearStaged();
  schedule();
}

function onKeydown(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    window.clearTimeout(timer);
    void flush();
  }
}

watch(title, () => schedule());

onMounted(() => {
  void refresh();
  void refreshPlugins();
  on("doc:changed", () => void refresh());
  window.addEventListener("keydown", onKeydown);
  // 验收用的测试钩子：不模拟鼠标，也不依赖内部编辑器实例
  const w = window as unknown as Record<string, unknown>;
  w.__recordSet = (html: string) => editor.value?.commands.setContent(html, { emitUpdate: true });
  w.__recordFlush = () => flush();
  w.__recordOpen = (id: string) => openDoc(id);
  w.__recordInsertStaged = () => insertStaged();
  w.__searchHits = () => hits.value.length;
  w.__pluginIds = () => plugins.value.map((item) => item.id);
  w.__pluginRefresh = () => refreshPlugins();
  w.__pluginActions = (id: string) => actions.value[id] || [];
  w.__pluginCall = (id: string, action: string) => runAction(id, action);
  w.__pluginToggle = (id: string) => {
    const item = plugins.value.find((entry) => entry.id === id);
    if (item) void togglePlugin(item);
  };
  w.__recordSearch = async (text: string) => {
    query.value = text;
    await runSearch();
    return hits.value.length;
  };
  w.__stagedCount = () => staging.items.length;
  w.__stagedKinds = () => staging.items.map((item) => item.kind);
  w.__recordBlocks = () => {
    const out: string[] = [];
    editor.value?.state.doc.descendants((node) => {
      if (node.type.name === "axonBlock") out.push(String(node.attrs.kind));
      return true;
    });
    return out;
  };
  w.__recordState = () => ({ id: currentId.value, title: title.value, status: status.value });
});

onBeforeUnmount(() => {
  window.clearTimeout(timer);
  window.removeEventListener("keydown", onKeydown);
  void flush();
});
</script>

<template>
  <div class="record" data-region="record">
    <aside class="tree" data-region="tree">
      <div class="search">
        <input v-model="query" placeholder="搜索正文…" @input="runSearch" />
        <button v-if="query" class="quiet" @click="resetSearch">×</button>
      </div>
      <ul v-if="query" class="results">
        <li v-for="hit in hits" :key="hit.id" @click="openDoc(hit.id)">
          <span class="name">{{ hit.title }}</span>
          <span class="snippet" v-html="snippetHtml(hit.snippet)"></span>
        </li>
        <li v-if="!hits.length" class="empty">没有匹配的记录</li>
      </ul>
      <template v-else>
        <button class="new" @click="createDoc">＋ 新建记录</button>
        <ul>
          <li
            v-for="item in docs"
            :key="item.id"
            :class="{ active: item.id === currentId }"
            @click="openDoc(item.id)"
          >
            <span class="name">{{ item.title }}</span>
            <span class="del" title="删除" @click="removeDoc(item.id, $event)">×</span>
          </li>
        </ul>
        <p v-if="!docs.length" class="empty">还没有记录</p>
      </template>
      <div class="plugins" data-region="plugins">
        <div class="plugins-title">插件</div>
        <div v-for="item in plugins" :key="item.id" class="plugin">
          <span class="pname">{{ item.name }}</span>
          <span class="pver">{{ item.version }}</span>
          <button class="quiet" @click="togglePlugin(item)">{{ item.enabled ? "停用" : "启用" }}</button>
          <span v-if="item.error" class="perr">{{ item.error }}</span>
        </div>
        <div v-for="item in plugins" :key="'a' + item.id" class="plugin-actions" v-show="item.enabled">
          <button
            v-for="action in actions[item.id] || []"
            :key="action"
            class="mini action"
            @click="runAction(item.id, action)"
          >{{ action.split('.').slice(1).join('.') }}</button>
        </div>
        <p v-if="actionResult" class="action-result" data-testid="plugin-action-result">{{ actionResult }}</p>
        <p v-if="!plugins.length" class="empty">把插件放进 &lt;状态目录&gt;/plugins</p>
      </div>
    </aside>

    <section class="editor">
      <input v-if="currentId" v-model="title" class="title" placeholder="标题" />
      <EditorContent v-if="currentId && editor" :editor="editor" class="body" />
      <p v-else class="hint">左侧新建或选择一条记录</p>
      <div v-if="staging.items.length" class="staging" data-region="staging">
        <span class="muted">暂存 {{ staging.items.length }} 段</span>
        <button @click="insertStaged">传送到记录</button>
        <button class="quiet" @click="clearStaged">丢弃</button>
      </div>
      <footer class="status">
        <span>{{ status }}</span>
        <button :disabled="!dirty" @click="flush">保存 (Ctrl+S)</button>
      </footer>
    </section>
  </div>
</template>

<style scoped>
.record {
  display: grid;
  grid-template-columns: 220px 1fr;
  height: 100%;
  min-height: 0;
}
.tree {
  border-right: 1px solid #1c1c20;
  padding: 8px;
  overflow: auto;
}
.search {
  display: flex;
  gap: 4px;
  padding: 6px 8px;
  border-bottom: 1px solid #1c1c20;
}
.search input {
  flex: 1;
  min-width: 0;
  background: #141418;
  border: 1px solid #2a2a31;
  color: #d7d7de;
  border-radius: 4px;
  padding: 4px 6px;
  font-size: 12px;
}
.results li {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  border-bottom: 1px solid #17171b;
  cursor: pointer;
}
.results li:hover {
  background: #1a1a20;
}
.results .snippet {
  color: #8b949e;
  font-size: 11px;
  line-height: 1.4;
}
.results :deep(mark) {
  background: #d29922;
  color: #000;
  padding: 0 1px;
  border-radius: 2px;
}
.new {
  width: 100%;
  margin-bottom: 8px;
}
.tree ul {
  list-style: none;
  padding: 0;
  margin: 0;
}
.tree li {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 4px 6px;
  border-radius: 4px;
  cursor: pointer;
  font-size: 13px;
}
.tree li:hover {
  background: #1a1a1f;
}
.tree li.active {
  background: #23232b;
}
.name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.del {
  color: #7a7a86;
}
.empty,
.hint {
  color: #6b6b76;
  font-size: 12px;
  padding: 8px;
}
.editor {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}
.title {
  border: 0;
  border-bottom: 1px solid #1c1c20;
  background: transparent;
  color: #e6e6ee;
  font-size: 18px;
  padding: 10px 14px;
  outline: none;
}
.body {
  flex: 1;
  overflow: auto;
  padding: 12px 14px;
}
.body :deep(.ProseMirror) {
  outline: none;
  min-height: 200px;
}
.body :deep(.ProseMirror h1) {
  font-size: 22px;
  margin: 8px 0;
}
.body :deep(.ProseMirror p) {
  margin: 6px 0;
  line-height: 1.7;
}
.body :deep(.ProseMirror code) {
  background: #1a1a1f;
  padding: 1px 4px;
  border-radius: 3px;
}
.staging {
  display: flex;
  align-items: center;
  gap: 8px;
  border-top: 1px solid #1c1c20;
  padding: 6px 12px;
  font-size: 12px;
  color: #c9c9d4;
}
.staging .muted {
  color: #8b949e;
}
.staging .quiet {
  background: transparent;
}
:deep(.axon-block) {
  border-left: 3px solid #3a3a44;
  border-radius: 3px;
  padding: 6px 10px;
  margin: 8px 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  white-space: pre-wrap;
  word-break: break-all;
  background: #141418;
}
:deep(.axon-block.axon-command) {
  border-left-color: #3b82f6;
}
:deep(.axon-block.axon-output) {
  border-left-color: #22c55e;
}
:deep(.axon-block.axon-transfer) {
  border-left-color: #d29922;
}
:deep(.axon-block.axon-note) {
  border-left-color: #a855f7;
}
.plugins {
  border-top: 1px solid #1c1c20;
  padding: 8px;
  font-size: 12px;
  color: #9a9aa5;
  margin-top: auto;
}
.plugins-title {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #6b6b75;
  margin-bottom: 4px;
}
.plugin {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 3px 0;
}
.plugin .pname {
  color: #d7d7de;
}
.plugin .pver {
  color: #6b6b75;
}
.plugin .perr {
  color: #f85149;
  flex-basis: 100%;
  font-size: 11px;
}
.status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border-top: 1px solid #1c1c20;
  padding: 6px 12px;
  font-size: 12px;
  color: #8b949e;
}
</style>
