<script setup lang="ts">
import { EditorContent, useEditor } from "@tiptap/vue-3";
import StarterKit from "@tiptap/starter-kit";
import { AxonBlock } from "../axonBlock";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { call, on } from "../axon";
import { getRichBlockRenderer } from "../richBlocks";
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
    editor.value.getText(),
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

type VersionItem = { index: number; at: string; chars: number };
const historyOpen = ref(false);
const versions = ref<VersionItem[]>([]);
const diffText = ref("");
const diffIndex = ref<number | null>(null);

async function openHistory() {
  if (!currentId.value) return;
  historyOpen.value = true;
  diffText.value = "";
  diffIndex.value = null;
  const result = await call<{ ok: boolean; versions: VersionItem[]; error?: string }>(
    "doc",
    "versions",
    [currentId.value],
  );
  versions.value = result?.ok ? result.versions : [];
  if (!result?.ok) status.value = `读历史失败：${result?.error ?? "未知错误"}`;
}

async function pickVersion(index: number) {
  if (!currentId.value) return;
  const result = await call<{ ok: boolean; diff: string; changed: boolean; error?: string }>(
    "doc",
    "diff",
    [currentId.value, index, true],
  );
  if (!result?.ok) {
    status.value = `比对失败：${result?.error ?? "未知错误"}`;
    return;
  }
  diffIndex.value = index;
  diffText.value = result.changed ? result.diff : "（这个版本和当前内容一样）";
}

async function restoreVersion(index: number) {
  if (!currentId.value || !editor.value) return;
  const result = await call<{ ok: boolean; html: string; error?: string }>("doc", "restore", [
    currentId.value,
    index,
  ]);
  if (!result?.ok) {
    status.value = `恢复失败：${result?.error ?? "未知错误"}`;
    return;
  }
  editor.value.commands.setContent(result.html || "<p></p>", { emitUpdate: false });
  status.value = "已恢复历史版本";
  await openHistory();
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
  // 验收脚本用：一次拿到「界面此刻的事实」（id/状态/历史条数/diff 是否已显示）。
  // 页面里的调用都是 async，runJavaScript 不会等 Promise，所以验收只能"发起 + 轮询"这个快照。
  w.__recordState = () => ({
    id: currentId.value,
    title: title.value,
    status: status.value,
    versions: versions.value.length,
    diff: diffText.value,
  });
  // 验收脚本用：打开指定记录并切到记录页（等价于用户点列表）
  w.__openRecord = async (id: string) => {
    await openDoc(String(id));
    return currentId.value;
  };
  w.__openRecordHistory = async () => {
    await openHistory();
    return versions.value.length;
  };
  // 验收脚本用：点第 index 个历史版本，等价于用户点列表里的那一行
  // 插件注册渲染器 / 重新装饰：node view 已经建好的外壳，直接按 kind 再跑一遍装饰函数
  const redecorate = (): void => {
    const root = editor.value?.view.dom;
    if (!root) return;
    root.querySelectorAll<HTMLElement>(".axon-block-wrap").forEach((wrap) => {
      const kind = String(wrap.dataset.kind || "output");
      const head = wrap.querySelector<HTMLElement>(".axon-block-head");
      const pre = wrap.querySelector<HTMLElement>("pre.axon-block");
      const render = getRichBlockRenderer(kind);
      if (!head || !pre || !render) return;
      head.replaceChildren();
      head.hidden = true;
      try {
        render({ kind, text: pre.textContent || "", el: wrap, head });
        head.hidden = head.childElementCount === 0;
      } catch (error) {
        head.hidden = false;
        head.textContent = `渲染器出错：${String((error as Error)?.message || error)}`;
      }
    });
  };
  window.addEventListener("axonops:richblocks-changed", redecorate);
  // 验收脚本用：插入一个指定 kind 的块（界面上的「插入块」菜单以后也走这里）
  w.__recordInsertBlock = (kind: string, text: string) => {
    editor.value
      ?.chain()
      .focus()
      .insertContent({ type: "axonBlock", attrs: { kind }, content: [{ type: "text", text }] })
      .run();
    return editor.value?.getHTML() ?? "";
  };
  // 拖动重排的键盘/按钮路径（HTML5 拖拽在 QtWebEngine 里不好断言，验收走这里）
  w.__recordMoveBlock = (index: number, delta: number) => {
    const editorRef = editor.value;
    if (!editorRef) return "";
    const doc = editorRef.state.doc;
    const target = index + delta;
    if (index < 0 || target < 0 || index >= doc.childCount || target >= doc.childCount) return "";
    const blocks = Array.from({ length: doc.childCount }, (_, i) => doc.child(i));
    if (blocks[index].type.name !== "axonBlock" || blocks[target].type.name !== "axonBlock") return "";
    // 两个块互换位置：从后往前删、按新顺序插回，避免位置漂移
    const first = Math.min(index, target);
    const second = Math.max(index, target);
    let from = 0;
    for (let i = 0; i < first; i += 1) from += blocks[i].nodeSize;
    const firstSize = blocks[first].nodeSize;
    const secondSize = blocks[second].nodeSize;
    // 两个位置互换：无论往上还是往下，插回去的顺序都是「后来的在前」
    const ordered = [blocks[second], blocks[first]];
    try {
      editorRef
        .chain()
        .command(({ tr }) => {
        // ProseMirror 的 insert 只收 Node 或 Fragment，数组会直接抛；逐个插
        tr.delete(from, from + firstSize + secondSize);
        let at = from;
        for (const node of ordered) {
          tr.insert(at, node);
          at += node.nodeSize;
        }
          return true;
        })
        .run();
    } catch (error) {
      console.error("重排失败：", error);
      return `ERROR: ${String((error as Error)?.message || error)}`;
    }
    return editorRef.getHTML();
  };
  w.__pickVersion = async (index: number) => {
    await pickVersion(Number(index));
    return diffText.value;
  };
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
        <button data-testid="btn-history" :disabled="!currentId" @click="openHistory">历史</button>
        <button :disabled="!dirty" @click="flush">保存 (Ctrl+S)</button>
      </footer>
      <aside v-if="historyOpen" class="history" data-testid="history-panel">
        <header>
          <strong>历史版本</strong>
          <span class="spacer" />
          <button class="quiet" data-testid="btn-history-close" @click="historyOpen = false">关闭</button>
        </header>
        <ul>
          <li
            v-for="item in versions"
            :key="item.index"
            :class="{ active: item.index === diffIndex }"
            :data-testid="`ver-${item.index}`"
            @click="pickVersion(item.index)"
          >
            <span>版本 {{ item.index + 1 }}</span>
            <span class="muted">{{ item.at }} · {{ item.chars }} 字</span>
            <button class="quiet" :data-testid="`btn-restore-${item.index}`" @click.stop="restoreVersion(item.index)">
              恢复
            </button>
          </li>
          <li v-if="!versions.length" class="muted empty">还没有历史版本（保存过一次之后才有）。</li>
        </ul>
        <pre v-if="diffText" class="diff" data-testid="history-diff">{{ diffText }}</pre>
      </aside>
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
  position: relative;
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
.history {
  position: absolute;
  inset: 0 0 0 auto;
  width: 420px;
  max-width: 70vw;
  background: #16161b;
  border-left: 1px solid #2a2a31;
  display: flex;
  flex-direction: column;
  z-index: 5;
}
.history header { display: flex; gap: 8px; align-items: center; padding: 8px 10px; border-bottom: 1px solid #2a2a31; }
.history header .spacer { flex: 1; }
.history ul { list-style: none; margin: 0; padding: 4px; overflow: auto; max-height: 40%; }
.history li { display: flex; gap: 8px; align-items: center; padding: 6px 8px; font-size: 12px; cursor: pointer; border-bottom: 1px solid #1d1d24; }
.history li.active { background: #1f2430; }
.history li .muted { color: #8b949e; }
.history .diff { flex: 1; margin: 0; padding: 8px 10px; overflow: auto; font-size: 12px; line-height: 1.5; white-space: pre-wrap; border-top: 1px solid #2a2a31; }
.history .empty { padding: 10px; }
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
