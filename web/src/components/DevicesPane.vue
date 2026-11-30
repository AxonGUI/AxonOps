<script setup lang="ts">
defineProps<{ active: string }>();
const devices = [{ id: "local", name: "本机", kind: "ConPTY / pty", ready: true }];
</script>

<template>
  <div class="pane">
    <div class="head">设备</div>
    <ul class="list">
      <li v-for="d in devices" :key="d.id" :class="{ on: d.id === active }">
        <span class="name">{{ d.name }}</span>
        <span class="kind">{{ d.kind }}</span>
      </li>
    </ul>
    <p class="hint">M1 起这里会出现 SSH / 串口 / 数据库连接。</p>
  </div>
</template>

<style scoped>
.pane { padding: 10px; display: flex; flex-direction: column; gap: 8px; }
.head { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .08em; }
.list { list-style: none; margin: 0; padding: 0; }
.list li { display: flex; flex-direction: column; padding: 6px 8px; border-radius: 6px; cursor: default; }
.list li.on { background: #232833; }
.name { color: var(--text); }
.kind { color: var(--muted); font-size: 11px; }
.hint { color: var(--muted); font-size: 11px; margin: 4px 2px; }
</style>
