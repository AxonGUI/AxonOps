<script setup lang="ts">
/**
 * 网络工具箱：端口扫描 + 会话流量。
 *
 * 两件事都是「看一眼就走」的排查动作，所以放在抽屉里而不是常驻面板：
 * 端口扫描要填参数、看结果；流量是实时数字，开着就得刷。
 */
import { onBeforeUnmount, ref } from "vue";

import { call } from "../axon";

type ScanRow = { port: number; open: boolean; elapsed_ms: number };

const visible = ref(false);
const tab = ref<"scan" | "traffic">("scan");

const host = ref("127.0.0.1");
const ports = ref("22,80,443,3000,8000,8080");
const timeout = ref(0.6);
const scanning = ref(false);
const error = ref("");
const result = ref<{ host: string; timeout: number; open: number; results: ScanRow[] } | null>(null);

type TrafficRow = {
  session: string;
  bytes_in: number;
  bytes_out: number;
  frames: number;
  elapsed: number;
  in_per_sec: number;
  out_per_sec: number;
};
const traffic = ref<TrafficRow[]>([]);
let timer: number | null = null;

function show(): void {
  visible.value = true;
  void refreshTraffic();
  if (timer === null) timer = window.setInterval(() => void refreshTraffic(), 1000);
}

function hide(): void {
  visible.value = false;
  if (timer !== null) {
    window.clearInterval(timer);
    timer = null;
  }
}

async function runScan(): Promise<void> {
  scanning.value = true;
  error.value = "";
  result.value = null;
  try {
    const reply = await call<Record<string, unknown>>("net", "scan", [
      host.value.trim(),
      ports.value.trim(),
      Number(timeout.value) || 0.6,
    ]);
    if (reply && typeof reply.error === "string") {
      error.value = reply.error;
      return;
    }
    result.value = reply as unknown as { host: string; timeout: number; open: number; results: ScanRow[] };
  } catch (exc) {
    error.value = String((exc as Error)?.message || exc);
  } finally {
    scanning.value = false;
  }
}

async function refreshTraffic(): Promise<void> {
  try {
    traffic.value = (await call<TrafficRow[]>("net", "traffic", [])) ?? [];
  } catch {
    traffic.value = [];
  }
}

function kb(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / 1024 / 1024).toFixed(1)} MB`;
}

defineExpose({ show, hide });

// 验收脚本用：直接切到某个页签并刷新
const w = window as unknown as Record<string, unknown>;
w.__openToolbox = (which: "scan" | "traffic") => {
  show();
  tab.value = which;
  return which;
};
w.__toolboxRows = () => traffic.value.map((row) => `${row.session} ${row.bytes_in} ${row.bytes_out}`);

onBeforeUnmount(() => {
  if (timer !== null) window.clearInterval(timer);
});
</script>

<template>
  <div v-if="visible" class="toolbox-mask" @click.self="hide()">
    <section class="toolbox" data-testid="toolbox">
      <header class="toolbox-head">
        <div class="tabs">
          <button :class="['tab', { on: tab === 'scan' }]" data-testid="toolbox-tab-scan" @click="tab = 'scan'">
            端口扫描
          </button>
          <button :class="['tab', { on: tab === 'traffic' }]" data-testid="toolbox-tab-traffic" @click="tab = 'traffic'">
            会话流量
          </button>
        </div>
        <button class="ghost" data-testid="toolbox-close" @click="hide()">关闭</button>
      </header>

      <div v-if="tab === 'scan'" class="toolbox-body">
        <form class="scan-form" @submit.prevent="runScan()">
          <label>主机 <input v-model="host" data-testid="scan-host" spellcheck="false" /></label>
          <label>端口 <input v-model="ports" data-testid="scan-ports" spellcheck="false" /></label>
          <label class="narrow">超时(s) <input v-model="timeout" type="number" step="0.1" min="0.1" max="5" /></label>
          <button class="primary" data-testid="scan-run" :disabled="scanning">{{ scanning ? "扫描中…" : "开始扫描" }}</button>
        </form>
        <p v-if="error" class="scan-error" data-testid="scan-error">{{ error }}</p>
        <table v-if="result" class="scan-table" data-testid="scan-result">
          <thead>
            <tr><th>端口</th><th>状态</th><th>耗时</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in result.results" :key="row.port">
              <td>{{ row.port }}</td>
              <td :class="row.open ? 'ok' : 'closed'">{{ row.open ? "开放" : "关闭" }}</td>
              <td>{{ row.elapsed_ms }} ms</td>
            </tr>
          </tbody>
        </table>
        <p v-if="result" class="scan-summary">{{ result.host }} 上 {{ result.results.length }} 个端口中 {{ result.open }} 个开放</p>
      </div>

      <div v-else class="toolbox-body">
        <p v-if="!traffic.length" class="empty">还没有打开的会话。</p>
        <table v-else class="scan-table" data-testid="traffic-table">
          <thead>
            <tr><th>会话</th><th>下行</th><th>上行</th><th>帧</th><th>速率</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in traffic" :key="row.session">
              <td>{{ row.session }}</td>
              <td>{{ kb(row.bytes_out) }}</td>
              <td>{{ kb(row.bytes_in) }}</td>
              <td>{{ row.frames }}</td>
              <td class="rate">↓{{ kb(row.out_per_sec) }}/s ↑{{ kb(row.in_per_sec) }}/s</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.toolbox-mask { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.28); display: flex; align-items: flex-start; justify-content: center; z-index: 60; }
.toolbox { width: min(760px, 92vw); margin-top: 10vh; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; box-shadow: 0 18px 40px rgba(0, 0, 0, 0.28); }
.toolbox-head { display: flex; align-items: center; justify-content: space-between; padding: 8px 12px; border-bottom: 1px solid var(--line); }
.tabs { display: flex; gap: 4px; }
.tab { background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 4px 10px; color: var(--muted); cursor: pointer; }
.tab.on { border-color: var(--line); background: var(--panel-2); color: var(--text); }
.toolbox-body { padding: 12px; }
.scan-form { display: flex; gap: 8px; align-items: flex-end; flex-wrap: wrap; }
.scan-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.scan-form label.narrow { width: 80px; }
.scan-form input { background: var(--input); border: 1px solid var(--line); border-radius: 6px; padding: 5px 8px; color: var(--text); min-width: 180px; }
.scan-form label.narrow input { min-width: 0; }
.scan-error { color: var(--danger); font-size: 12px; }
.scan-table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12.5px; }
.scan-table th { text-align: left; color: var(--muted); font-weight: 500; border-bottom: 1px solid var(--line); padding: 4px 6px; }
.scan-table td { border-bottom: 1px solid var(--line-soft); padding: 4px 6px; font-variant-numeric: tabular-nums; }
.scan-table td.ok { color: var(--accent); }
.scan-table td.closed { color: var(--muted); }
.scan-summary { margin: 8px 0 0; font-size: 12px; color: var(--muted); }
.rate { color: var(--muted); }
.empty { color: var(--muted); font-size: 12.5px; }
</style>
