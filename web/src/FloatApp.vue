<template>
  <div class="float" data-region="float">
    <AiPane />
  </div>
</template>

<script setup lang="ts">
import AiPane from "./components/AiPane.vue";
</script>

<style scoped>
.float { height: 100vh; background: var(--bg, #1b1b1f); }
</style>
