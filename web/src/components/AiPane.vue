<template>
  <div class="pane" data-testid="ai" data-region="ai">
    <div class="head">
      <span>AI</span>
      <label class="toggle">
        <input type="checkbox" :checked="enabled" @change="toggle(($event.target as HTMLInputElement).checked)" />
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
        <p v-if="error" class="error">{{ error }}</p>
      </div>
      <form class="input" @submit.prevent="submit">
        <input v-model="draft" placeholder="问点什么，或者让它提议一次操作" />
        <button type="submit">发送</button>
      </form>
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { call } from "../axon";

type Message = { role: string; content: string };
type Conversation = { id: number; title: string };

const enabled = ref(false);
const conversations = ref<Conversation[]>([]);
const currentId = ref(0);
const messages = ref<Message[]>([]);
const draft = ref("");
const error = ref("");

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
  }
}

async function submit() {
  const text = draft.value.trim();
  if (!text) return;
  if (!currentId.value) await newConversation();
  draft.value = "";
  error.value = "";
  const result = (await call("ai", "send", [String(currentId.value), text])) as
    | { ok: boolean; messages?: Message[]; error?: string }
    | null;
  if (result?.ok) messages.value = result.messages || [];
  else error.value = String(result?.error || "发送失败");
  messages.value = ((await call("ai", "messages", [String(currentId.value)])) as Message[] | null) || messages.value;
}

onMounted(async () => {
  await loadSettings();
  const w = window as unknown as Record<string, unknown>;
  w.__aiToggle = (value: boolean) => toggle(value);
  w.__aiSend = async (text: string) => {
    draft.value = text;
    await submit();
    return messages.value;
  };
  w.__aiMessages = () => messages.value;
  w.__aiEnabled = () => enabled.value;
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
.input { display: flex; gap: 6px; }
.input input { flex: 1; background: transparent; border: 1px solid var(--border); color: var(--text); padding: 6px 8px; border-radius: 4px; }
.input button { padding: 6px 12px; border: 1px solid var(--border); background: transparent; color: var(--text); border-radius: 4px; cursor: pointer; }
.muted { color: var(--muted); font-size: 12px; margin: 0; }
.error { color: #f06a6a; font-size: 12px; margin: 0; }
</style>
