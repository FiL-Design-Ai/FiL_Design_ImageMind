<script setup lang="ts">
defineProps<{ provider: string }>();
</script>

<template>
  <svg class="provider-logo" :data-provider="provider" viewBox="0 0 24 24"
    fill="none" aria-hidden="true" focusable="false">
    <!-- Original vector marks drawn for the picker; no downloaded brand assets. -->
    <g v-if="provider === 'ollama'" stroke="#e8e9df" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round">
      <path d="M7.5 9.2C5.7 6.7 6.1 3.3 7 3.1c1-.2 2.8 2.4 3.2 4.5a8 8 0 0 1 3.6 0c.4-2.1 2.2-4.7 3.2-4.5.9.2 1.3 3.6-.5 6.1a6.4 6.4 0 0 1 2 4.8c0 3.2-2.5 5.9-6.5 5.9s-6.5-2.7-6.5-5.9a6.4 6.4 0 0 1 2-4.8Z"/>
      <path d="M9.6 12.5h.1m4.6 0h.1m-4.1 3.7c.5.8 1.3.8 1.7.2.4.6 1.2.6 1.7-.2"/>
    </g>
    <g v-else-if="provider === 'lmstudio'" stroke="#a49cff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
      <path d="M4.5 16.8V7.2l3.9 5.2 3.7-5.2v9.6m3.3 0 4.1-9.6"/>
      <path d="M17.9 16.8h1.6"/>
    </g>
    <g v-else-if="provider === 'comfy_local'" stroke="#c1df77" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round">
      <path d="M3.3 6.5h6l2 2.7h9.4v9.2H3.3z"/>
      <circle cx="8" cy="14" r="1.2"/><circle cx="16" cy="14" r="1.2"/>
      <path d="M9.2 14h5.6"/>
    </g>
    <g v-else-if="provider === 'openai'" stroke="#e3f2e7" stroke-width="1.45" stroke-linejoin="round">
      <path v-for="turn in 6" :key="turn" :transform="`rotate(${(turn - 1) * 60} 12 12)`"
        d="M9.1 10.3v-4a3.7 3.7 0 0 1 7.3-.9m-7.3 1 5 2.9v5.6"/>
    </g>
    <path v-else-if="provider === 'groq'" d="M18.5 7.1a7.6 7.6 0 1 0 .2 9.5V12h-6"
      stroke="#ff754d" stroke-width="2.35" stroke-linecap="round" stroke-linejoin="round"/>
    <g v-else-if="provider === 'google'" stroke-width="2.6">
      <path d="M5.2 8.6a7.6 7.6 0 0 1 12.1-2.2" stroke="#f36a63"/>
      <path d="M5.2 15.4a7.5 7.5 0 0 1 0-6.8" stroke="#f8ce5b"/>
      <path d="M17.2 17.6a7.6 7.6 0 0 1-12-2.2" stroke="#63bd78"/>
      <path d="M12.1 12h7.3c0 2.3-.8 4.3-2.2 5.6" stroke="#75a6ff"/>
    </g>
    <g v-else-if="provider === 'openrouter'" stroke="#d4b9fc" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
      <path d="M3 12h4.5c4.5 0 4.4-5.5 8.2-5.5H21M7.5 12c4.5 0 4.4 5.5 8.2 5.5H21M18.1 3.6 21 6.5l-2.9 2.9m0 5.2 2.9 2.9-2.9 2.9"/>
    </g>
    <g v-else-if="provider === 'cloudflare'" fill="#ff9e50">
      <path d="M2.1 16.8a3.5 3.5 0 0 1 4.2-3.4 5.6 5.6 0 0 1 11.1-.6 3.2 3.2 0 0 1 4.5 3v1H2.1Z"/>
      <path d="M5 18h14v1.2H5z" opacity=".65"/>
    </g>
    <g v-else-if="provider === 'huggingface'">
      <circle cx="12" cy="11.5" r="7.5" fill="#ffd872"/>
      <path d="M8.2 10.4h.2m7.2 0h.2m-6.5 3a3 3 0 0 0 5.4 0" stroke="#573717" stroke-width="1.45" stroke-linecap="round"/>
      <path d="M6.8 15.8 4.6 13l-1.1 2.7 3.9 4.2m9.8-4.1 2.2-2.8 1.1 2.7-3.9 4.2" stroke="#ffe096" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>
    </g>
    <g v-else-if="provider === 'deepinfra'" stroke="#66cfe8" stroke-width="1.55" stroke-linejoin="round">
      <path d="m3.8 8 8.2-4.1L20.2 8 12 12.1 3.8 8Zm0 4 8.2 4.1 8.2-4.1M3.8 16l8.2 4.1 8.2-4.1"/>
    </g>
    <g v-else stroke="currentColor" stroke-width="1.6" stroke-linejoin="round">
      <rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 10h16m-12 4h3"/>
    </g>
  </svg>
</template>

<style scoped>
.provider-logo {
  display: block;
  flex: none;
  box-sizing: content-box;
  width: 20px;
  height: 20px;
  padding: 3px;
  border: 1px solid var(--fil-border);
  border-radius: 6px;
  background: #141711;
  color: #b6d473;
}
</style>
