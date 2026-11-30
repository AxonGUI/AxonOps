<script setup lang="ts">
import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import { onBeforeUnmount, onMounted, ref } from "vue";
import { call, decodeChunk, hasBackend, on } from "../axon";

const props = defineProps<{ session: string; kind?: "local" | "ssh"; connId?: number }>();
const host = ref<HTMLDivElement | null>(null);
let term: Terminal | null = null;
let fit: FitAddon | null = null;
let unsubscribe: (() => void) | null = null;
let observer: ResizeObserver | null = null;

async function syncSize() {
  if (!term || !fit) return;
  fit.fit();
  await call("terminal", "resize", [props.session, term.cols, term.rows]);
}

onMounted(async () => {
  if (!host.value) return;
  term = new Terminal({
    fontFamily: '"Cascadia Mono", "Consolas", "Noto Sans Mono", monospace',
    fontSize: 13,
    cursorBlink: true,
    convertEol: false,
    scrollback: 5000,
    theme: { background: "#14161a", foreground: "#d7dce5" },
  });
  fit = new FitAddon();
  term.loadAddon(fit);
  term.open(host.value);

  term.onData((data) => {
    void call("terminal", "write", [props.session, data]);
  });

  observer = new ResizeObserver(() => void syncSize());
  observer.observe(host.value);

  if (!hasBackend()) {
    term.write("这是纯网页形态：没有后端，终端不可用。\r\n");
    return;
  }

  unsubscribe = on("term:data", (session, chunk) => {
    if (session !== props.session || typeof chunk !== "string") return;
    term?.write(decodeChunk(chunk));
  });

  if (props.kind === "ssh" && props.connId) {
    const result = await call<{ ok: boolean; error?: string }>("conn", "open_ssh", [
      props.connId,
      props.session,
      term.cols,
      term.rows,
    ]);
    if (!result?.ok) term.write(`\r\n[连接失败] ${result?.error ?? "未知错误"}\r\n`);
  } else {
    await call("terminal", "open", [props.session, term.cols, term.rows]);
  }
  await syncSize();
});

onBeforeUnmount(() => {
  unsubscribe?.();
  observer?.disconnect();
  void call("terminal", "close", [props.session]);
  term?.dispose();
  term = null;
});
</script>

<template>
  <div ref="host" class="term" data-testid="terminal" />
</template>

<style scoped>
.term { flex: 1; min-height: 0; padding: 6px 4px 0 8px; background: #14161a; }
</style>
