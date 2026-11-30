<template>
  <div class="pane" data-testid="ai" data-region="ai">
    <div class="head">
      <span>AI</span>
      <label class="toggle">
        <input
          type="checkbox"
          data-testid="ai-toggle"
          :checked="enabled"
          @change="toggle(($event.target as HTMLInputElement).checked)"
        />
        <span>{{ enabled ? "已打开（scripted）" : "默认关" }}</span>
      </label>
    </div>
    <p v-if="!enabled" class="muted">
      默认关。打开后模型只能<b>提议</b>动作；危险动作要你按确认键，插件与 AI 都不能自己执行。
    </p>
    <template v-else>
      <div class="conversations">
        <button class="new" @click="newConversation">＋ 新对话</button>
        <span v-for="item in conversations" :key="item.id"
              class="conv" :class="{ active: item.id === currentId }" @click="open(item.id)">
          {{ item.title }}
        </span>
      </div>
      <div class="messages">
        <div v-for="(message, index) in messages" :key="index" class="message" :class="message.role">
          <span class="who">{{ message.role === "user" ? "你" : "模型" }}</span>
          <span class="text">{{ message.content }}</span>
        </div>
        <div v-if="streaming" class="message assistant streaming" data-testid="ai-streaming">
          <span class="who">模型</span>
          <span class="text">{{ streaming }}</span>
        </div>
        <p v-if="error" class="error">{{ error }}</p>
      </div>
      <details class="tools">
        <summary>工具（逐项开关；红色的要按确认）</summary>
        <label v-for="tool in tools" :key="tool.name" class="tool" :class="tool.risk">
          <input type="checkbox" :checked="tool.enabled" @change="toggleTool(tool.name, ($event.target as HTMLInputElement).checked)" />
          <code>{{ tool.name }}</code>
          <span>{{ tool.description }}</span>
        </label>
      </details>
      <div v-if="pending.length" class="pending" data-region="pending">
        <div v-for="item in pending" :key="item.id" class="proposal">
          <span>模型想执行 <code>{{ item.tool }}</code>：{{ JSON.stringify(item.args) }}</span>
          <span class="actions">
            <button @click="confirm(item.id)">允许</button>
            <button class="reject" @click="reject(item.id)">拒绝</button>
          </span>
        </div>
      </div>
      <form class="input" @submit.prevent="submit">
        <input v-model="draft" placeholder="问点什么，或者让它提议一次操作" />
        <button type="submit">发送</button>
      </form>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from "vue";
import { call, on } from "../axon";

type Message = { role: string; content: string };
type Conversation = { id: number; title: string };
type Tool = { name: string; risk: string; description: string; enabled: boolean };
type Pending = { id: string; tool: string; risk: string; args: Record<string, unknown> };

const enabled = ref(false);
const conversations = ref<Conversation[]>([]);
const currentId = ref(0);
const messages = ref<Message[]>([]);
const draft = ref("");
const error = ref("");
const tools = ref<Tool[]>([]);
const pending = ref<Pending[]>([]);
// 流式回复：边收边显示，落库以 send 返回的整段为准（流只是「过程」，不是第二个真值）
const streaming = ref("");
const chunks = ref(0);
let stopChunks: (() => void) | null = null;

async function loadSettings() {
  const settings = (await call("ai", "settings", [])) as { enabled?: boolean } | null;
  enabled.value = Boolean(settings?.enabled);
}

async function loadConversations() {
  conversations.value = ((await call("ai", "conversations", [])) as Conversation[] | null) || [];
}

async function open(id: number) {
  currentId.value = id;
  messages.value = ((await call("ai", "messages", [String(id)])) as Message[] | null) || [];
}

async function loadTools() {
  tools.value = ((await call("ai", "tools", [])) as Tool[] | null) || [];
  pending.value = ((await call("ai", "pending", [])) as Pending[] | null) || [];
}

async function toggleTool(name: string, value: boolean) {
  await call("ai", "set_tool", [name, value]);
  await loadTools();
}

async function confirm(id: string) {
  await call("ai", "confirm", [id]);
  await loadTools();
}

async function reject(id: string) {
  await call("ai", "reject", [id]);
  await loadTools();
}

async function newConversation() {
  const created = (await call("ai", "create", ["新对话"])) as { id?: number } | null;
  if (created?.id) {
    await loadConversations();
    await open(created.id);
  }
}

async function toggle(value: boolean) {
  const result = (await call("ai", "configure", [JSON.stringify({ enabled: value, mode: "scripted" })])) as
    | { ok: boolean }
    | null;
  enabled.value = Boolean(result?.ok && value);
  if (enabled.value) {
    await loadConversations();
    if (!currentId.value && conversations.value.length) await open(conversations.value[0].id);
    if (!currentId.value) await newConversation();
    await loadTools();
  }
}

async function submit() {
  const text = draft.value.trim();
  if (!text) return;
  if (!currentId.value) await newConversation();
  draft.value = "";
  error.value = "";
  streaming.value = "";
  chunks.value = 0;
  const result = (await call("ai", "send", [String(currentId.value), text])) as
    | { ok: boolean; messages?: Message[]; error?: string; tool_calls?: Array<Record<string, unknown>> }
    | null;
  streaming.value = "";
  if (result?.ok) messages.value = result.messages || [];
  else error.value = String(result?.error || "发送失败");
  messages.value = ((await call("ai", "messages", [String(currentId.value)])) as Message[] | null) || messages.value;
  // 模型提议了工具：白工具已执行、红工具进了待确认，两种都要立刻反映到界面上
  if (result?.tool_calls?.length) {
    await loadTools();
  }
}

onMounted(async () => {
  await loadSettings();
  stopChunks = on("ai:chunk", (payload: unknown) => {
    const item = (Array.isArray(payload) ? payload[0] : payload) as
      | { conversation_id?: string | number; text?: string }
      | undefined;
    if (!item?.text) return;
    if (item.conversation_id != null && String(item.conversation_id) !== String(currentId.value)) return;
    streaming.value += item.text;
    chunks.value += 1;
    const w = window as unknown as Record<string, unknown>;
    w.__aiChunks = chunks.value;
    w.__aiStreaming = streaming.value;
  });
  const w = window as unknown as Record<string, unknown>;
  w.__aiToggle = (value: boolean) => toggle(value);
  w.__aiSend = async (text: string) => {
    draft.value = text;
    await submit();
    return messages.value;
  };
  w.__aiMessages = () => messages.value;
  w.__aiSetTool = (name: string, value: boolean) => toggleTool(name, value);
  w.__aiTools = () => tools.value;
  w.__aiPropose = async (tool: string, args: string) => {
    const result = await call("ai", "propose", [tool, args]);
    await loadTools();  // 待确认操作要立刻出现在卡片里
    return result;
  };
  w.__aiPending = () => pending.value;
  w.__aiConfirm = (id: string) => confirm(id);
  w.__aiReject = (id: string) => reject(id);
  w.__aiReload = () => loadTools();
  w.__aiEnabled = () => enabled.value;
});
onBeforeUnmount(() => {
  stopChunks?.();
});
</script>

<style scoped>
.pane { padding: 12px; display: flex; flex-direction: column; gap: 8px; min-height: 0; }
.head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .08em; }
.toggle { display: flex; align-items: center; gap: 6px; text-transform: none; letter-spacing: 0; }
.conversations { display: flex; flex-wrap: wrap; gap: 6px; }
.new, .conv { font-size: 12px; background: transparent; border: 1px solid var(--border); color: var(--text); padding: 3px 8px; border-radius: 4px; cursor: pointer; }
.conv.active { border-color: var(--accent); color: var(--accent); }
.messages { flex: 1; overflow: auto; display: flex; flex-direction: column; gap: 8px; min-height: 80px; }
.message { display: flex; gap: 8px; font-size: 13px; }
.message .who { color: var(--muted); flex: none; width: 32px; }
.message.user .text { color: var(--text); }
.message.assistant .text { color: var(--accent); }
.tools { font-size: 12px; color: var(--muted); }
.tools summary { cursor: pointer; }
.tool { display: flex; gap: 6px; align-items: baseline; padding: 2px 0; }
.tool.dangerous code { color: #f0a35e; }
.pending { display: flex; flex-direction: column; gap: 6px; }
.proposal { display: flex; justify-content: space-between; gap: 8px; border: 1px solid #f0a35e; border-radius: 4px; padding: 6px 8px; font-size: 12px; }
.proposal .actions { display: flex; gap: 6px; flex: none; }
.proposal button { border: 1px solid var(--border); background: transparent; color: var(--text); border-radius: 4px; padding: 2px 8px; cursor: pointer; }
.proposal .reject { color: #f06a6a; }
.input { display: flex; gap: 6px; }
.input input { flex: 1; background: transparent; border: 1px solid var(--border); color: var(--text); padding: 6px 8px; border-radius: 4px; }
.input button { padding: 6px 12px; border: 1px solid var(--border); background: transparent; color: var(--text); border-radius: 4px; cursor: pointer; }
.muted { color: var(--muted); font-size: 12px; margin: 0; }
.error { color: #f06a6a; font-size: 12px; margin: 0; }
</style>