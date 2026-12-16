<script setup lang="ts">
/**
 * FiLNeuroCleaner — the two cleanup switches (mirrors nodes/node_cleaner.py).
 *
 * This panel was here once before and was removed: two booleans that native
 * ComfyUI widgets already covered did not repay a DOM widget, hidden widgets
 * and a synced state proxy. It is back because the pack is judged as a set —
 * a node with bare canvas widgets among fourteen themed panels reads as the
 * one that was left unfinished, whatever the machinery costs.
 *
 * The labels are the node's own: `display_name`, `label_on` and `label_off`
 * from node_cleaner.py, through the same locale keys, so the switch text stays
 * in one place and stays translated.
 */
import { computed } from "vue";
import { FilToggle } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import type { FilNodeState } from "@/nodes2/filState";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

function boolField(name: string, fallback: boolean) {
  return computed<"ON" | "OFF">({
    get: () => ((props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback) ? "ON" : "OFF"),
    set: (v: "ON" | "OFF") => { props.state.nodeState[name] = v === "ON"; },
  });
}

const cleanVram = boolField("clean_vram", true);
const unloadModels = boolField("unload_models", true);

// The label names the action ("Flush GPU cache", "Unload models") and the
// switch position says whether it will happen — the earlier "name — caption"
// compound ("GPU cache — flush") ellipsised past reading at the 250px node
// width, and the owner picked the action-first wording in the live review.
</script>

<template>
  <div class="fil-clean-root">
    <div class="fil-clean-row">
      <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 2v3m6-3v3m-6 14v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3"/><path d="M9 9h6v6H9z"/></svg>
      <FilToggle :model-value="cleanVram"
        :label="t('nc_clean_vram_label', '🧹 Flush GPU cache').replace(/^🧹\s*/, '')"
        :title="t('nc_clean_vram', 'Flush GPU CUDA cache.')"
        @update:model-value="(v) => (cleanVram = v)" />
    </div>
    <div class="fil-clean-row">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 2 9 5-9 5-9-5zM3 12l9 5 9-5M3 17l9 5 9-5"/></svg>
      <FilToggle :model-value="unloadModels"
        :label="t('nc_unload_models_label', '🧠 Unload models').replace(/^🧠\s*/, '')"
        :title="t('nc_unload_models', 'Unload every model ComfyUI currently holds in memory.')"
        @update:model-value="(v) => (unloadModels = v)" />
    </div>
  </div>
</template>

<style scoped>
.fil-clean-root { display: grid; background: transparent !important; box-shadow: none !important; gap: 5px; padding: 5px 2px; }
.fil-clean-row {
  display: grid; grid-template-columns: 16px minmax(0,1fr); align-items: center; gap: 8px;
  background: var(--fil-ui-panelAlt, var(--fil-surface-2));
  padding: 5px 10px; border-radius: var(--fil-field-radius);
}
.fil-clean-row:hover { background: var(--fil-ui-hover, var(--fil-surface-3)); }
.fil-clean-row svg { width: 16px; height: 16px; stroke: var(--fil-muted); fill: none; stroke-width: 1.7; stroke-linejoin: round; stroke-linecap: round; }
.fil-clean-row:has(.on) svg { stroke: var(--fil-accent); }
.fil-clean-row :deep(.fil-w-toggle-label) { font-size: 12px; }
</style>
