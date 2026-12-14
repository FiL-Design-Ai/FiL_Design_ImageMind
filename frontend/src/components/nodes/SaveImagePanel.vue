<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import type { SaveImagePanelState } from "./saveImagePanel.js";

const props = defineProps<{ state: SaveImagePanelState }>();
const host = ref<HTMLElement | null>(null);
let dispose: (() => void) | undefined;

onMounted(() => {
  if (host.value) dispose = props.state.mount(host.value);
});
onBeforeUnmount(() => dispose?.());
</script>

<template>
  <div ref="host" class="fil-save-image" />
</template>
