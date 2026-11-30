<template>
  <div class="pane" data-testid="ai">
    <div class="head">AI</div>
    <p>默认关闭。M5 起这里接 DSH，所有功能以工具形式暴露，逐项开关、危险操作要确认。</p>
    <p class="muted">M0 只占位。</p>
  </div>
</template>

<style scoped>
.pane { padding: 12px; display: flex; flex-direction: column; gap: 8px; }
.head { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: .08em; }
p { margin: 0; color: var(--text); }
.muted { color: var(--muted); font-size: 12px; }
</style>
