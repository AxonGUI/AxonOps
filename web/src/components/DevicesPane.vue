<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { call, hasBackend, on } from "../axon";

defineProps<{ active: string }>();
const emit = defineEmits<{ (e: "connect", payload: { session: string; connId: number; name: string; protocol: string }): void }>();

interface Profile {
  id: number;
  name: string;
  host: string;
  port: number;
  username: string;
  auth: string;
  known_hosts: string;
  protocol?: string;
}

interface TransferItem {
  id: string;
  name: string;
  direction: string;
  total: number;
  done: number;
  state: string;
  error: string;
}

const profiles = ref<Profile[]>([]);
const transfers = ref<TransferItem[]>([]);
const error = ref("");
const formOpen = ref(false);
const form = ref<{
  name: string; host: string; port: number; username: string;
  auth: string; known_hosts: string; password: string; protocol: string; jump_ids: number[];
  serial_baud: number; serial_parity: string;
}>({ name: "", host: "", port: 22, username: "", auth: "agent", known_hosts: "strict", password: "", protocol: "ssh", jump_ids: [], serial_baud: 115200, serial_parity: "none" });

async function refresh() {
  if (!hasBackend()) return;
  profiles.value = (await call<Profile[]>("conn", "list")) ?? [];
  transfers.value = (await call<TransferItem[]>("transfer", "list")) ?? [];
}

let unsubscribe: (() => void) | null = null;

onMounted(() => {
  // 传输进度是"瞬时事件"，列表才是能重新读回来的账；两者都接上
  unsubscribe = on("transfer:progress", () => {
    void call<TransferItem[]>("transfer", "list").then((items) => {
      transfers.value = items ?? [];
    });
  });
});

onUnmounted(() => unsubscribe?.());

async function save() {
  error.value = "";
  const payload: Record<string, unknown> = { ...form.value };
  if (payload.protocol === "serial") {
    payload.serial_config = { baud: form.value.serial_baud, parity: form.value.serial_parity };
    delete payload.serial_baud;
    delete payload.serial_parity;
  }
  const result = await call<{ ok: boolean; id?: number; error?: string }>("conn", "save", [payload]);
  if (!result?.ok) {
    error.value = result?.error ?? "保存失败";
    return;
  }
  formOpen.value = false;
  form.value = { name: "", host: "", port: 22, username: "", auth: "agent", known_hosts: "strict", password: "", protocol: "ssh", jump_ids: [], serial_baud: 115200, serial_parity: "none" };
  await refresh();
}

function protocolLabel(p: Profile): string {
  if (p.protocol === "serial") return "serial";
  return p.protocol === "telnet" ? "telnet" : "ssh";
}

function onProtocol() {
  // 切换协议时把端口带到默认值，省得用户忘了改（23/22 都是常见默认）
  form.value.port = form.value.protocol === "telnet" ? 23 : form.value.protocol === "serial" ? 0 : 22;
}

async function remove(id: number) {
  await call("conn", "delete", [id]);
  await refresh();
}

onMounted(refresh);
defineExpose({ refresh });
</script>

<template>
  <div class="pane">
    <div class="head">
      设备
      <button class="mini" data-testid="new-conn" @click="formOpen = !formOpen">+</button>
    </div>

    <form v-if="formOpen" class="form" data-testid="conn-form" @submit.prevent="save">
      <input v-model="form.name" placeholder="名称" required />
      <input v-model="form.host" placeholder="主机" required />
      <div class="row">
        <select v-model="form.protocol" data-testid="conn-protocol" @change="onProtocol">
          <option value="ssh">SSH</option>
          <option value="telnet">Telnet</option>
          <option value="serial">串口</option>
        </select>
        <input v-model.number="form.port" type="number" min="1" max="65535" />
        <input v-model="form.username" placeholder="用户名" />
      </div>
      <div class="row" v-if="form.protocol === 'ssh'">
        <input
          v-if="form.auth === 'password'"
          v-model="form.password"
          type="password"
          placeholder="密码（存进系统钥匙串，不落库）"
        />
        <select v-model="form.auth">
          <option value="agent">SSH agent</option>
          <option value="key">私钥文件</option>
          <option value="password">密码</option>
        </select>
        <select v-model="form.known_hosts">
          <option value="strict">严格校验</option>
          <option value="accept-new">首次信任</option>
          <option value="off">不校验</option>
        </select>
      </div>
      <div class="row" v-if="form.protocol === 'serial'">
        <input v-model.number="form.serial_baud" type="number" min="300" placeholder="波特率" />
        <select v-model="form.serial_parity">
          <option value="none">无校验</option>
          <option value="even">偶校验</option>
          <option value="odd">奇校验</option>
        </select>
      </div>
      <label v-if="form.protocol === 'ssh'" class="jumps">
        跳板（按顺序，可多选）
        <select v-model="form.jump_ids" multiple data-testid="conn-jumps">
          <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
      </label>
      <p v-if="error" class="err">{{ error }}</p>
      <button type="submit">保存</button>
    </form>

    <section class="transfers" v-if="transfers.length" data-region="transfers">
      <div class="trow" v-for="t in transfers" :key="t.id" :class="t.state">
        <span class="tname">{{ t.name }}</span>
        <span class="tstate">
          {{ t.state === "done" ? "完成" : t.state === "failed" ? "失败" : Math.round((t.done / Math.max(t.total, 1)) * 100) + "%" }}
        </span>
      </div>
    </section>

    <ul class="list">
      <li :class="{ on: active === 'local' }" @click="emit('connect', { session: 'local', connId: 0, name: '本机', protocol: 'local' })">
        <span class="name">本机</span>
        <span class="kind">pty / ConPTY</span>
      </li>
      <li
        v-for="p in profiles"
        :key="p.id"
        :class="{ on: active === `ssh-${p.id}` }"
        @click="emit('connect', { session: `conn-${p.id}`, connId: p.id, name: p.name, protocol: p.protocol || 'ssh' })"
      >
        <span class="name">{{ p.name }}</span>
        <span class="kind">{{ protocolLabel(p) }} · {{ p.protocol === 'serial' ? p.host : `${p.username || '—'}@${p.host}:${p.port}` }}</span>
        <button class="del" title="删除" @click.stop="remove(p.id)">×</button>
      </li>
    </ul>
    <p class="hint">{{ profiles.length ? "点设备开终端；× 删除档案" : "还没有 SSH 连接，点 + 新建" }}</p>
  </div>
</template>

<style scoped>
.pane { padding: 10px; display: flex; flex-direction: column; gap: 8px; }
.head { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .08em; display: flex; justify-content: space-between; }
.mini { background: #2a3140; color: var(--text); border: 0; border-radius: 4px; width: 20px; height: 20px; cursor: pointer; }
.list { list-style: none; margin: 0; padding: 0; }
.list li { position: relative; display: flex; flex-direction: column; padding: 6px 8px; border-radius: 6px; cursor: pointer; }
.list li:hover { background: #1e232d; }
.list li.on { background: #232833; }
.name { color: var(--text); }
.kind { color: var(--muted); font-size: 11px; }
.del { position: absolute; right: 6px; top: 6px; background: transparent; border: 0; color: var(--muted); cursor: pointer; }
.hint { color: var(--muted); font-size: 11px; margin: 4px 2px; }
.form { display: flex; flex-direction: column; gap: 6px; padding: 8px; background: #1a1e26; border-radius: 6px; }
.form input, .form select { background: #14161a; border: 1px solid #2a3140; color: var(--text); border-radius: 4px; padding: 4px 6px; min-width: 0; }
.row { display: flex; gap: 6px; }
.row > * { flex: 1; }
.err { color: #f2777a; font-size: 11px; margin: 0; }
.transfers { border-top: 1px solid #333; margin-top: 8px; padding-top: 6px; }
.transfers .trow { display: flex; justify-content: space-between; font-size: 12px; padding: 2px 8px; color: var(--dim, #9aa); }
.transfers .trow.done { color: var(--ok, #4c9); }
.transfers .trow.failed { color: var(--err, #e66); }
</style>
