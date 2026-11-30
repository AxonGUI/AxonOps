<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import AiPane from "./components/AiPane.vue";
import ToolDrawer from "./components/ToolDrawer.vue";
import PluginPanelDock from "./components/PluginPanelDock.vue";
import { installRichBlocksBridge } from "./richBlocks";
import { installPluginPanelsBridge, listPanels } from "./pluginPanels";
import DevicesPane from "./components/DevicesPane.vue";
import RecordPane from "./components/RecordPane.vue";
import RunDrawer from "./components/RunDrawer.vue";
import ScriptsPane from "./components/ScriptsPane.vue";
import TerminalPane from "./components/TerminalPane.vue";
import { call, decodeChunk, on } from "./axon";
import { bytesFromBase64, createDecoder } from "./encoding";
import { encoding, setEncoding } from "./encodingState";
import { RawRing } from "./rawRing";
import { stage } from "./staging";

type CenterTab = "terminal" | "record" | "scripts";
const tab = ref<CenterTab>("terminal");
const activeSession = ref("local");
const activeKind = ref<"local" | "ssh" | "telnet" | "serial">("local");
const activeConn = ref(0);

// 验收脚本按 window.__termText 判断「终端有没有回显」——把它放在 App 层，
// 这样即使终端面板还没挂载，事件也不会丢。
const termText = ref("");
const runCenter = ref<{ show: () => void } | null>(null);
const toolbox = ref<{ show: () => void } | null>(null);
const panelDock = ref<{ show: (id?: string) => void; hide: () => void } | null>(null);
/** 有面板才显示入口：没有插件注册面板时不该多一个点不出东西的按钮。 */
const panelCount = ref(0);
const syncPanelCount = (): void => {
  panelCount.value = listPanels().length;
};
const runningCount = ref(0);

type Transfer = { session: string; done: number; total: number };
const transfers = ref<Transfer[]>([]);

function onConnect(payload: { session: string; connId: number; name: string; protocol: string }) {
  activeKind.value = !payload.connId
    ? "local"
    : payload.protocol === "telnet"
      ? "telnet"
      : payload.protocol === "serial"
        ? "serial"
        : "ssh";
  activeConn.value = payload.connId;
  activeSession.value = payload.session;
  tab.value = "terminal";
}

/** 插件声明的 Web 渲染器：源码由 Python 侧读出（在用户数据目录，和打包后的 web 根不在一起）。 */
async function loadPluginRenderers(): Promise<void> {
  try {
    const scripts = (await call<Array<{ id: string; source: string }>>("plugin", "web_scripts", [])) ?? [];
    for (const item of scripts) {
      try {
        new Function(item.source)();
      } catch (error) {
        console.warn(`插件 ${item.id} 的渲染器执行失败：`, error);
      }
    }
    window.dispatchEvent(new CustomEvent("axonops:richblocks-changed"));
  } catch {
    // 纯网页形态没有后端，忽略
  }
}

onMounted(() => {
  installRichBlocksBridge();
  installPluginPanelsBridge();
  syncPanelCount();
  window.addEventListener("axonops:panels-changed", syncPanelCount);
  void loadPluginRenderers();
  const w = window as unknown as Record<string, unknown>;
  w.__openPluginPanels = (panelId?: string) => {
    panelDock.value?.show(panelId);
    return listPanels().map((p) => p.id);
  };
  w.__pluginPanels = () => listPanels();
  w.__termText = "";
  w.__centerTab = (value: CenterTab) => {
    tab.value = value;
    return tab.value;
  };
  // 验收脚本从这里发起通道调用（runJavaScript 不 await async 函数，所以结果落到 __axResult）
  w.__ax = async (controller: string, func: string, args: unknown[]) => {
    w.__axResult = null;
    try {
      w.__axResult = { done: true, ok: true, value: await call(controller, func, args) };
    } catch (error) {
      w.__axResult = { done: true, ok: false, error: String(error) };
    }
  };
  // 验收与快捷键都走这个入口：把当前终端里选中的文本（或最近输出）放进暂存区
  w.__stage = (kind: string, text: string) => {
    stage(kind as "command" | "output" | "note", String(text));
    return true;
  };
  on("transfer:progress", (session, done, total) => {
    const list = transfers.value.filter((t) => t.session !== session);
    list.push({ session: String(session), done: Number(done), total: Number(total) });
    transfers.value = list;
  });
  // 验收脚本按 `__termText` 判断回显，所以 App 层也留一份原始字节：
  // 用户切编码时，这段文本要跟着重新解，否则验收看到的是旧编码的乱码。
  const rings = new Map<string, RawRing>();
  const decoders = new Map<string, TextDecoder>();
  const ringOf = (session: string) => {
    let ring = rings.get(session);
    if (!ring) {
      ring = new RawRing(1_000_000);
      rings.set(session, ring);
      decoders.set(session, createDecoder(encoding.value));
    }
    return ring;
  };
  const rebuild = () => {
    let text = "";
    for (const [session, ring] of rings) {
      if (ring.size === 0) continue;
      decoders.set(session, createDecoder(encoding.value));
      text += createDecoder(encoding.value).decode(ring.concat());
    }
    termText.value = text;
    w.__termText = text;
  };
  watch(encoding, rebuild);
  w.__setEncoding = (value: string) => setEncoding(value);

  // 底部状态栏的「N 个运行中」：queued/started/done 三类事件足够推算，
  // 不用为了一个数字去轮询后端。
  on("test:queued", () => {
    runningCount.value += 1;
  });
  on("test:done", () => {
    runningCount.value = Math.max(0, runningCount.value - 1);
  });
  w.__openRunCenter = () => {
    runCenter.value?.show();
    return true;
  };

  on("term:data", (session, chunk) => {
    if (typeof chunk !== "string") return;
    const bytes = bytesFromBase64(chunk);
    ringOf(String(session)).push(bytes);
    let decoder = decoders.get(String(session));
    if (!decoder) {
      decoder = createDecoder(encoding.value);
      decoders.set(String(session), decoder);
    }
    const text = decoder.decode(bytes, { stream: true });
    termText.value += text;
    w.__termText = (w.__termText as string) + text;
  });
});
</script>

<template>
  <div class="shell">
    <header class="topbar">
      <strong>AxonOps</strong>
      <span class="muted">带留痕的远程操作台</span>
      <span class="spacer" />
      <span class="muted">M0 骨架</span>
    </header>

    <div v-if="transfers.length" class="transfers" data-region="transfers">
      <span v-for="t in transfers" :key="t.session" class="transfer">
        {{ t.session }} · {{ Math.round((t.done / Math.max(t.total, 1)) * 100) }}%
      </span>
    </div>

    <main class="body">
      <aside class="col left" data-region="devices">
        <DevicesPane
          :active="activeSession"
          @connect="onConnect"
        />
      </aside>

      <section class="col center" data-region="center">
        <nav class="tabs">
          <button :class="{ on: tab === 'terminal' }" @click="tab = 'terminal'">终端</button>
          <button :class="{ on: tab === 'record' }" @click="tab = 'record'">记录</button>
          <button :class="{ on: tab === 'scripts' }" @click="tab = 'scripts'">脚本</button>
        </nav>
        <TerminalPane
      v-show="tab === 'terminal'"
      :key="activeSession"
      :session="activeSession"
      :kind="activeKind"
      :conn-id="activeConn"
    />
        <RecordPane v-show="tab === 'record'" />
        <ScriptsPane v-show="tab === 'scripts'" />
      </section>

      <aside class="col right" data-region="ai">
        <AiPane />
      </aside>
    </main>

    <footer class="statusbar">
      <span class="dot" /> {{ activeSession }} · UTF-8
      <span class="spacer" />
      <button class="ghost" data-testid="btn-toolbox" @click="toolbox?.show()">工具箱</button>
      <button
        v-if="panelCount > 0"
        class="ghost"
        data-testid="btn-plugin-panels"
        @click="panelDock?.show()"
      >
        插件面板 · {{ panelCount }}
      </button>
      <button class="ghost" data-testid="btn-run-center" @click="runCenter?.show()">
        运行中心 · {{ runningCount }} 个运行中
      </button>
      <span class="muted">{{ termText.length }} 字符</span>
    </footer>
    <RunDrawer ref="runCenter" />
    <ToolDrawer ref="toolbox" />
    <PluginPanelDock ref="panelDock" />
  </div>
</template>

<style scoped>
.transfers {
  display: flex;
  gap: 12px;
  padding: 4px 12px;
  border-bottom: 1px solid #1c1c20;
  font-size: 12px;
  color: #8b949e;
}
.transfer {
  white-space: nowrap;
}

.shell { display: flex; flex-direction: column; height: 100%; }
.topbar { display: flex; gap: 10px; align-items: center; padding: 0 14px; height: 38px; background: var(--panel); border-bottom: 1px solid var(--line); }
.spacer { flex: 1; }
.muted { color: var(--muted); }
.body { flex: 1; display: flex; min-height: 0; }
.col { min-width: 0; display: flex; flex-direction: column; }
.left { width: 240px; border-right: 1px solid var(--line); background: var(--panel); }
.center { flex: 1; }
.right { width: 320px; border-left: 1px solid var(--line); background: var(--panel); }
.tabs { display: flex; gap: 2px; padding: 6px 8px 0; background: var(--panel); border-bottom: 1px solid var(--line); }
.tabs button { background: transparent; border: 0; color: var(--muted); padding: 6px 14px; cursor: pointer; border-bottom: 2px solid transparent; }
.tabs button.on { color: var(--text); border-bottom-color: var(--accent); }
.statusbar { display: flex; gap: 8px; align-items: center; height: 26px; padding: 0 12px; font-size: 12px; color: var(--muted); background: var(--panel); border-top: 1px solid var(--line); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: #3ecf8e; }
.ghost { background: transparent; border: 1px solid var(--line); color: var(--muted); border-radius: 4px; font-size: 11px; padding: 2px 8px; cursor: pointer; }
.ghost:hover { color: var(--text); }
</style>
