<script setup lang="ts">
import { EditorContent, useEditor } from "@tiptap/vue-3";
import StarterKit from "@tiptap/starter-kit";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { call, on } from "../axon";
import { clearStaged, staging, takeStaged } from "../staging";

type DocItem = { id: string; title: string; updated: string };

const docs = ref<DocItem[]>([]);
const currentId = ref("");
const title = ref("");
const status = ref("未打开文档");
const saving = ref(false);

const editor = useEditor({
  content: "<p></p>",
  extensions: [StarterKit],
  onUpdate: () => schedule(),
});

let timer: number | undefined;
const dirty = computed(() => Boolean(currentId.value) && !saving.value);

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

function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

/** 传送：把暂存区里的片段按顺序插到光标处（代码块），然后清空暂存区。 */
function insertStaged() {
  if (!editor.value || !staging.items.length) return;
  const html = staging.items
    .map((item) => `<pre><code>${escapeHtml(item.text)}</code></pre>`)
    .join("");
  editor.value.chain().focus().insertContent(html).run();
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
  on("doc:changed", () => void refresh());
  window.addEventListener("keydown", onKeydown);
  // 验收用的测试钩子：不模拟鼠标，也不依赖内部编辑器实例
  const w = window as unknown as Record<string, unknown>;
  w.__recordSet = (html: string) => editor.value?.commands.setContent(html, { emitUpdate: true });
  w.__recordFlush = () => flush();
  w.__recordOpen = (id: string) => openDoc(id);
  w.__recordInsertStaged = () => insertStaged();
  w.__stagedCount = () => staging.items.length;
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
    <aside class="tree">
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
