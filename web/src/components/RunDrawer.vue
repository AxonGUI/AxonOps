<script setup lang="ts">
/**
 * 运行中心：正在跑 / 排队的 + 最近的历史。
 *
 * 为什么抽屉而不是独立页：运行时用户仍在终端里操作，查看运行状态不该
 * 把终端挤走。历史只存摘要（脚本、结果、耗时、用例数），完整日志在
 * 记录页里。
 */
import { ref } from "vue";
import { call, on } from "../axon";

type RunItem = {
  run_id: string;
  script: string;
  params: Record<string, unknown>;
  state: string;
  exit_code: number | null;
  error: string;
  started: number;
  ended: number | null;
  duration: number;
  passed: number;
  failed: number;
};

const visible = ref(false);
const items = ref<RunItem[]>([]);
const busy = ref(false);
const error = ref("");

const STATE_LABEL: Record<string, string> = {
  queued: "排队",
  running: "运行中",
  done: "通过",
  failed: "失败",
  cancelled: "已取消",
  error: "起不来",
};

async function refresh() {
  busy.value = true;
  try {
    items.value = (await call<RunItem[]>("testing", "history", [50])) ?? [];
    error.value = "";
  } catch (exc) {
    error.value = String(exc);
  } finally {
    busy.value = false;
  }
}

function show() {
  visible.value = true;
  void refresh();
}

function hide() {
  visible.value = false;
}

async function cancel(runId: string) {
  try {
    await call("testing", "cancel", [runId]);
  } finally {
    await refresh();
  }
}

function ago(started: number): string {
  const seconds = Math.max(0, Date.now() / 1000 - started);
  if (seconds < 60) return `${seconds.toFixed(0)} 秒前`;
  if (seconds < 3600) return `${(seconds / 60).toFixed(0)} 分钟前`;
  return `${(seconds / 3600).toFixed(1)} 小时前`;
}

function summary(item: RunItem): string {
  const parts: string[] = [];
  if (item.passed) parts.push(`${item.passed} 通过`);
  if (item.failed) parts.push(`${item.failed} 失败`);
  if (item.error) parts.push(item.error.slice(0, 60));
  return parts.join(" · ") || "—";
}

// 运行状态变化时刷新（抽屉开着才刷新，避免后台空转）
on("test:queued", () => void (visible.value && refresh()));
on("test:started", () => void (visible.value && refresh()));
on("test:done", () => void (visible.value && refresh()));

defineExpose({ show, hide, refresh });
</script>

<template>
  <div v-if="visible" class="mask" data-testid="run-drawer" @click.self="hide">
    <div class="drawer">
      <header>
        <strong>运行中心</strong>
        <span class="muted">{{ items.length }} 条</span>
        <span class="spacer" />
        <button class="ghost" :disabled="busy" @click="refresh">刷新</button>
        <button class="ghost" data-testid="btn-run-close" @click="hide">关闭</button>
      </header>
      <p v-if="error" class="err">{{ error }}</p>
      <ul class="list">
        <li v-for="item in items" :key="item.run_id" class="item" :data-state="item.state">
          <div class="line">
            <span class="chip" :data-state="item.state">{{ STATE_LABEL[item.state] ?? item.state }}</span>
            <code class="script">{{ item.script }}</code>
            <span class="spacer" />
            <span class="muted">{{ ago(item.started) }} · {{ item.duration.toFixed(1) }}s</span>
            <button
              v-if="item.state === 'queued' || item.state === 'running'"
              class="ghost"
              :data-testid="`btn-cancel-${item.run_id}`"
              @click="cancel(item.run_id)"
            >
              取消
            </button>
          </div>
          <div class="detail muted">{{ summary(item) }}</div>
        </li>
        <li v-if="items.length === 0" class="muted empty">还没有运行过脚本。</li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.mask {
  position: fixed;
  inset: 0;
  background: rgb(0 0 0 / 45%);
  display: flex;
  justify-content: flex-end;
  z-index: 40;
}
.drawer {
  width: 520px;
  max-width: 92vw;
  height: 100%;
  background: var(--panel);
  border-left: 1px solid var(--line);
  display: flex;
  flex-direction: column;
}
header {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
}
.spacer { flex: 1; }
.muted { color: var(--muted); }
.ghost {
  background: transparent;
  border: 1px solid var(--line);
  color: var(--text);
  border-radius: 4px;
  font-size: 12px;
  padding: 3px 8px;
  cursor: pointer;
}
.list { list-style: none; margin: 0; padding: 6px 8px; overflow: auto; }
.item { padding: 8px 6px; border-bottom: 1px solid #1b1d22; }
.line { display: flex; gap: 8px; align-items: center; font-size: 13px; }
.chip { font-size: 11px; padding: 1px 6px; border-radius: 8px; background: #2a2f36; }
.chip[data-state="running"] { background: #2d4a3a; color: #9be8b8; }
.chip[data-state="queued"] { background: #3b3a2a; color: #e8df9b; }
.chip[data-state="done"] { background: #24402f; color: #7ee2a8; }
.chip[data-state="failed"], .chip[data-state="error"] { background: #4a2a2a; color: #f0a0a0; }
.chip[data-state="cancelled"] { background: #3a3a3a; color: #bbb; }
.script { font-size: 12px; }
.detail { font-size: 12px; margin-top: 3px; }
.err { color: #f08a8a; font-size: 12px; padding: 0 12px; }
.empty { padding: 16px 12px; }
</style>
