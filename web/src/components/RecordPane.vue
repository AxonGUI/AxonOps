<script setup lang="ts">
import { ref } from "vue";
import { call, hasBackend } from "../axon";

const text = ref("# 新建记录\n\n");
const path = ref("");
const status = ref("未保存");

async function save() {
  if (!hasBackend()) { status.value = "无后端"; return; }
  const target = path.value || "record.mdoc";
  const result = await call<{ ok: boolean; path?: string; error?: string }>("doc", "save", [target, text.value]);
  status.value = result.ok ? `已保存 ${result.path}` : `失败：${result.error}`;
  if (result.ok && result.path) path.value = result.path;
}

async function reload() {
  if (!hasBackend() || !path.value) { status.value = "先保存一次"; return; }
  const result = await call<{ ok: boolean; text?: string; error?: string }>("doc", "load", [path.value]);
  if (result.ok && typeof result.text === "string") { text.value = result.text; status.value = "已读取"; }
  else status.value = `失败：${result.error}`;
}
</script>

<template>
  <div class="record" data-testid="record">
    <div class="bar">
      <input v-model="path" placeholder="record.mdoc" />
      <button @click="save">保存</button>
      <button @click="reload">读取</button>
      <span class="status">{{ status }}</span>
    </div>
    <textarea v-model="text" spellcheck="false" />
  </div>
</template>

<style scoped>
.record { flex: 1; display: flex; flex-direction: column; min-height: 0; }
.bar { display: flex; gap: 8px; align-items: center; padding: 8px; border-bottom: 1px solid var(--line); }
.bar input { flex: 1; background: #14161a; color: var(--text); border: 1px solid var(--line); border-radius: 4px; padding: 4px 8px; }
.bar button { background: #232833; color: var(--text); border: 1px solid var(--line); border-radius: 4px; padding: 4px 10px; cursor: pointer; }
.status { color: var(--muted); font-size: 12px; }
textarea { flex: 1; resize: none; border: 0; outline: none; background: #14161a; color: var(--text); padding: 10px 12px; font: 13px/1.6 "Cascadia Mono", Consolas, monospace; }
</style>
