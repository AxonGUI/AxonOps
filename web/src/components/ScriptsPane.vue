<script setup lang="ts">
/**
 * 自动化面板：左边脚本列表，右边代码 + 参数 + 运行日志。
 *
 * 为什么脚本在中间区而不是记录页：脚本是「可执行的文档」，要能改、能跑、能看输出；
 * 记录页负责编排证据，不负责编辑代码（docs/05-automation.md）。
 */
import { onMounted, onBeforeUnmount, ref } from "vue";
import { call, on } from "../axon";
import { stage } from "../staging";

type ScriptItem = { name: string; size: number };
type CaseItem = { nodeid: string; outcome: string; duration: number; message: string };
type Status = {
  run_id: string;
  script: string;
  state: string;
  lines: string[];
  cases: CaseItem[];
  exit_code: number | null;
  error: string;
};

const scripts = ref<ScriptItem[]>([]);
const current = ref("");
const code = ref("");
const paramsText = ref("{}");
const log = ref<string[]>([]);
const cases = ref<CaseItem[]>([]);
const state = ref("idle");
const runId = ref("");
let stagedRun = "";
const error = ref("");
let poll: number | undefined;

async function loadScripts() {
  const list = await call("testing", "list_scripts", []);
  scripts.value = Array.isArray(list) ? (list as ScriptItem[]) : [];
}

async function open(name: string) {
  const result = await call("testing", "read_script", [name]);
  if (!result || typeof result !== "object" || !(result as { ok: boolean }).ok) return;
  current.value = name;
  code.value = String((result as { code?: string }).code || "");
  log.value = [];
  cases.value = [];
  state.value = "idle";
}

async function save() {
  if (!current.value) return;
  await call("testing", "write_script", [current.value, code.value]);
}

async function run() {
  if (!current.value) return;
  error.value = "";
  log.value = [];
  cases.value = [];
  const started = await call("testing", "run", [current.value, paramsText.value, 600]);
  if (!started || typeof started !== "object" || !(started as { ok: boolean }).ok) {
    error.value = String((started as { error?: string })?.error || "启动失败");
    state.value = "error";
    return;
  }
  runId.value = String((started as { run_id?: string }).run_id || "");
  const position = Number((started as { position?: number }).position || 1);
  if (position > 1) {
    state.value = "queued";
    log.value = [`[排队] 第 ${position} 位：前一条跑完才开始（同一时刻只跑一个，免得两条用例抢设备）`];
  } else {
    state.value = "running";
  }
  window.clearInterval(poll);
  poll = window.setInterval(async () => {
    const status = (await call("testing", "status", [runId.value])) as Status | { ok: false };
    if (!status || !("run_id" in status)) return;
    log.value = status.lines;
    cases.value = status.cases;
    if (status.state !== "running" && status.state !== "queued") {
      state.value = status.state;
      window.clearInterval(poll);
      if (runId.value && stagedRun !== runId.value) {
        stagedRun = runId.value;
        stageRunResult();
      }
    }
  }, 400);
}

/** 跑完自动进暂存区：记录页那边点「传送到记录」就落成一条 test 块。 */
function stageRunResult() {
  const passed = cases.value.filter((item) => item.outcome === "passed").length;
  const total = cases.value.length;
  const failed = cases.value.filter((item) => item.outcome !== "passed");
  const head = `脚本 ${current.value}：${passed}/${total} 通过（${state.value}）`;
  const detail = failed.map((item) => `✗ ${item.nodeid}\n${item.message}`).join("\n\n");
  stage("test", detail ? `${head}\n\n${detail}` : head);
}

async function stop() {
  if (runId.value) await call("testing", "cancel", [runId.value]);
}

onMounted(() => {
  void loadScripts();
  on("test:output", (...args: unknown[]) => {
    const [id, line] = args;
    if (String(id) === runId.value) log.value = [...log.value, String(line)];
  });
  const w = window as unknown as Record<string, unknown>;
  w.__scriptSelect = (name: string) => open(name);
  w.__scriptRun = (params: string) => {
    paramsText.value = params;
    return run();
  };
  w.__scriptState = () => state.value;
  w.__scriptCurrent = () => current.value;
  w.__scriptError = () => error.value;
  w.__scriptCases = () => cases.value.map((item) => item.outcome);
  w.__scriptLog = () => log.value.join("\n");
});

onBeforeUnmount(() => window.clearInterval(poll));
</script>

<template>
  <div class="scripts" data-region="scripts">
    <aside class="list">
      <div class="title">脚本</div>
      <ul>
        <li
          v-for="item in scripts"
          :key="item.name"
          :class="{ active: item.name === current }"
          @click="open(item.name)"
        >
          {{ item.name }}.py
        </li>
      </ul>
      <p v-if="!scripts.length" class="empty">把 pytest 脚本放进 &lt;状态目录&gt;/scripts</p>
    </aside>

    <section class="editor">
      <div class="row">
        <span class="name">{{ current || "未选择脚本" }}</span>
        <input v-model="paramsText" class="params" title="参数（JSON）" />
        <button :disabled="!current" @click="save">保存</button>
        <button :disabled="!current || state === 'running'" @click="run">运行</button>
        <button v-if="state === 'running'" class="quiet" @click="stop">停止</button>
        <span class="state" :data-state="state">{{ state }}</span>
      </div>
      <textarea v-model="code" class="code" spellcheck="false" />
      <div v-if="error" class="error">{{ error }}</div>
      <div class="cases">
        <span
          v-for="item in cases"
          :key="item.nodeid"
          class="case"
          :data-outcome="item.outcome"
          :title="item.message"
        >
          {{ item.nodeid.split("::").pop() }}
        </span>
      </div>
      <pre class="log">{{ log.join("\n") }}</pre>
    </section>
  </div>
</template>

<style scoped>
.scripts { display: flex; height: 100%; min-height: 0; }
.list { width: 160px; border-right: 1px solid var(--line); padding: 8px; overflow: auto; }
.list .title { font-size: 11px; text-transform: uppercase; color: var(--muted); margin-bottom: 4px; }
.list ul { list-style: none; margin: 0; padding: 0; }
.list li { padding: 4px 6px; border-radius: 4px; cursor: pointer; font-size: 12px; }
.list li:hover { background: #1a1a20; }
.list li.active { background: #1f2937; color: #fff; }
.list .empty { color: var(--muted); font-size: 11px; }
.editor { flex: 1; min-width: 0; display: flex; flex-direction: column; padding: 8px; gap: 6px; }
.row { display: flex; gap: 6px; align-items: center; }
.row .name { font-size: 12px; color: var(--text); min-width: 90px; }
.row .params { flex: 1; min-width: 80px; background: #141418; border: 1px solid #2a2a31; color: var(--text); border-radius: 4px; padding: 3px 6px; font-size: 12px; }
.row .state { font-size: 11px; color: var(--muted); }
.row .state[data-state="failed"], .row .state[data-state="error"] { color: #f85149; }
.row .state[data-state="done"] { color: #3fb950; }
.code { flex: 1; min-height: 120px; background: #101014; color: #d7d7de; border: 1px solid #2a2a31; border-radius: 4px; padding: 8px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 12.5px; resize: none; }
.cases { display: flex; flex-wrap: wrap; gap: 4px; }
.case { font-size: 11px; padding: 1px 6px; border-radius: 10px; background: #1a1a20; color: var(--muted); }
.case[data-outcome="passed"] { background: #12301c; color: #3fb950; }
.case[data-outcome="failed"] { background: #3d1418; color: #f85149; }
.log { height: 130px; overflow: auto; margin: 0; background: #0d0d10; border: 1px solid #22222a; border-radius: 4px; padding: 6px 8px; font-size: 11.5px; color: #9a9aa5; }
.error { color: #f85149; font-size: 12px; }
</style>
