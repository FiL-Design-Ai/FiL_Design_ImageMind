<script setup lang="ts">
import { usePanelText } from "@/composables/usePanelText";
const tr = usePanelText();
import { computed, watch } from "vue";
import type { FilNodeState } from "@/nodes2/filState";
import { findFilWidget } from "@/nodes2/util";
import { useI18n } from "@/composables/useI18n";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

// This panel was the only one with no hover text at all. The wording is the
// same key the backend puts on the native `enable` widget's tooltip, so both
// paths say the same thing in the same language.
const hint = computed(() =>
  t(
    "tt_switch_enable",
    "ON passes the input signal through. OFF sends `None` downstream, and the rest of the graph keeps running.",
  ),
);

const enable = computed({
  get: () => Boolean(props.state.nodeState.enable ?? true),
  set: (val: boolean) => {
    props.state.nodeState.enable = val;
    const w = props.state.node ? findFilWidget(props.state.node, "enable") : null;
    if (w) w.value = val;
  },
});

function toggle() {
  enable.value = !enable.value;
}

// Mirror an *external* write — a workflow load, an undo, anything that assigns
// `nodeState.enable` without going through the computed's setter — onto the
// native widget the backend actually reads.
//
// The guard has to compare against the widget, not against `enable.value`:
// that getter reads the very same `nodeState.enable` this watcher fires on, so
// `enable.value !== boolVal` was always false and the whole body was dead. A
// click was unaffected (it goes through the setter, which writes the widget
// itself), which is why the panel always looked right while the widget could
// sit on a stale value.
watch(
  () => props.state.nodeState.enable,
  (val) => {
    if (val === undefined) return;
    const boolVal = Boolean(val);
    const w = props.state.node ? findFilWidget(props.state.node, "enable") : null;
    if (w && Boolean(w.value) !== boolVal) {
      w.value = boolVal;
    }
  },
);
</script>

<template>
  <div class="fil-switch-panel">
    <button
      type="button"
      class="fil-switch-btn"
      :class="{ 'is-on': enable, 'is-off': !enable }"
      :aria-pressed="enable"
      :title="hint"
      :aria-label="hint"
      @click="toggle"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="4" cy="13" r="2"/><circle cx="20" cy="13" r="2"/>
        <path :d="enable ? 'M6 13h12' : 'M6 12l10-7'"/>
      </svg>
      <span class="fil-switch-text">{{ enable ? tr("ON", "ВКЛ") : tr("OFF", "ВЫКЛ") }}</span>
      <span class="fil-signal-track" aria-hidden="true"></span>
    </button>
  </div>
</template>

<style scoped>
.fil-switch-panel { padding: 5px 2px; }
.fil-switch-btn {
  display: flex; align-items: center; gap: 9px; width: 100%; height: 36px;
  padding: 0 10px; border-radius: var(--fil-field-radius); border: 0;
  background: var(--fil-ui-panelAlt, var(--fil-surface-2)); color: var(--fil-muted);
  font-family: inherit; font-size: 12px; font-weight: 600; cursor: pointer;
}
.fil-switch-btn:hover { background: var(--fil-ui-hover, var(--fil-surface-3)); }
.fil-switch-btn:focus-visible { outline: 2px solid var(--fil-accent); }
.fil-switch-btn.is-on { color: var(--fil-accent); }
.fil-switch-btn svg { width: 18px; height: 18px; stroke: currentColor; fill: none; stroke-width: 2; stroke-linecap: round; }
.fil-signal-track { margin-left: auto; width: 36px; height: 20px; padding: 2px; background: var(--fil-ui-line); border-radius: 12px; box-sizing: border-box; }
.fil-signal-track::before { content: ""; display: block; width: 16px; height: 16px; background: white; border-radius: 50%; }
.is-on .fil-signal-track { background: var(--fil-accent); }
.is-on .fil-signal-track::before { transform: translateX(16px); }
@media (prefers-reduced-motion: no-preference) { .fil-signal-track::before { transition: transform .14s; } }
</style>
