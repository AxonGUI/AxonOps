<script setup lang="ts">
import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { call, hasBackend, on } from "../axon";
import { bytesFromBase64, createDecoder, ENCODINGS } from "../encoding";
import { encoding, setEncoding } from "../encodingState";
import { RawRing } from "../rawRing";
import { stage } from "../staging";

const props = defineProps<{ session: string; kind?: "local" | "ssh" | "telnet" | "serial"; connId?: number }>();
const host = ref<HTMLDivElement | null>(null);
let decoder: TextDecoder | null = null;
/** 原始字节：切编码时按新编码重放，否则已经显示出来的乱码改不掉。 */
let raw: RawRing | null = null;
const RAW_LIMIT = 1_000_000;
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

  raw = new RawRing(RAW_LIMIT);
  unsubscribe = on("term:data", (session, chunk) => {
    if (session !== props.session || typeof chunk !== "string") return;
    const bytes = bytesFromBase64(chunk);
    raw?.push(bytes);
    decoder ??= createDecoder(encoding.value);
    term?.write(decoder.decode(bytes, { stream: true }));
  });

  const opener =
    props.kind === "telnet" ? "open_telnet" : props.kind === "serial" ? "open_serial" : "open_ssh";
  if ((props.kind === "ssh" || props.kind === "telnet" || props.kind === "serial") && props.connId) {
    const result = await call<{ ok: boolean; error?: string }>("conn", opener, [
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

/**
 * 切编码：先换解码器，再把缓冲区里已有内容按新编码重放一遍。
 *
 * 重放依赖 `RawRing` 保留的原始字节；只留解出来的字符串是改不回来的。
 */
function applyEncoding() {
  decoder = createDecoder(encoding.value);
  replay();
}

/**
 * 用新编码把缓冲区里的原始字节重新解一遍，然后整屏重画。
 *
 * 重画的是解码后的「原始输出」，ANSI 序列一起回来，所以颜色和光标位置
 * 都不会丢——这一点和按行重排文本不同。
 */
function replay() {
  if (!term || !raw) return;
  term.reset();
  decoder = createDecoder(encoding.value);
  const bytes = raw.concat();
  if (bytes.length > 0) term.write(decoder.decode(bytes));
}

watch(encoding, applyEncoding);

/** 记录当前选区；没有选区就取最近 30 行（终端里常这么用：看见错误 → 记下来）。 */
function capture() {
  if (!term) return;
  const selected = term.getSelection();
  if (selected.trim()) {
    stage("output", selected);
    return;
  }
  const buffer = term.buffer.active;
  const end = buffer.baseY + buffer.cursorY;
  const start = Math.max(0, end - 30);
  const lines: string[] = [];
  for (let i = start; i <= end; i += 1) {
    const line = buffer.getLine(i);
    if (line) lines.push(line.translateToString(true));
  }
  stage("output", lines.join("\n"));
}

onBeforeUnmount(() => {
  unsubscribe?.();
  observer?.disconnect();
  void call("terminal", "close", [props.session]);
  term?.dispose();
  term = null;
});
</script>

<template>
  <div class="term-wrap">
    <select
      class="encoding"
      :value="encoding"
      data-testid="box-encoding"
      title="设备发来的字节按这个编码显示；中文乱码时切 GBK"
      @change="setEncoding(($event.target as HTMLSelectElement).value)"
    >
      <option v-for="item in ENCODINGS" :key="item.value" :value="item.value">{{ item.label }}</option>
    </select>
    <div ref="host" class="term" data-testid="terminal" />
    <button class="capture" title="把选中的文本（没有选区就取最近 30 行）放进暂存区" @click="capture">
      ＋ 记录这段
    </button>
  </div>
</template>

<style scoped>
.term-wrap {
  position: relative;
  display: flex;
  flex: 1;
  min-height: 0;
}
.term {
  flex: 1;
  min-height: 0;
  padding: 6px 4px 0 8px;
  background: #14161a;
}
.encoding {
  position: absolute;
  top: 8px;
  right: 12px;
  z-index: 2;
  font-size: 12px;
  opacity: 0.6;
}
.encoding:hover {
  opacity: 1;
}
.capture {
  position: absolute;
  right: 12px;
  bottom: 10px;
  font-size: 12px;
  opacity: 0.75;
}
.capture:hover {
  opacity: 1;
}
</style>
