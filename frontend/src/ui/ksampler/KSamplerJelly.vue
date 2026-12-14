<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { createSallyJellyMotion, type JellyMotion } from "@/ui/jelly/jelly-sally-motion.js";
import { widgetMotionPreference } from "@/ui/jelly/widget-motion.js";

const props = defineProps<{
  label: string;
  title?: string;
  min: number;
  max: number;
  exactMax: number;
  step: number;
  precision: number;
  disabled?: boolean;
}>();
const model = defineModel<number>({ required: true });
const rail = ref<HTMLElement>();
const shape = ref<HTMLElement>();
const readout = ref<HTMLElement>();
const slider = ref<HTMLInputElement>();
const exact = ref<HTMLInputElement>();
const editing = ref(false);
const ready = ref(false);
const draft = ref(0);
const format = (value: number) => value.toFixed(props.precision);
const sliderValue = computed(() => Math.min(props.max, Math.max(props.min, model.value)));
const position = computed(() => (sliderValue.value - props.min) * 100 / (props.max - props.min));

let motion: JellyMotion | undefined;
let lastPosition = position.value;
let dragging = false;
let keyboardTimer: ReturnType<typeof setTimeout> | undefined;
onMounted(() => {
  if (!rail.value || !shape.value || !readout.value) return;
  motion = createSallyJellyMotion(rail.value, shape.value, readout.value,
    () => format(model.value), widgetMotionPreference(rail.value, true));
  motion.setValue(position.value);
  ready.value = true;
});
watch(model, () => {
  const target = position.value;
  if (dragging || keyboardTimer !== undefined) motion?.move(target - lastPosition, (rail.value?.clientWidth ?? 0) / 100);
  lastPosition = target;
  motion?.setValue(target);
});
watch(() => props.disabled, (disabled) => {
  if (disabled) {
    editing.value = false;
    release();
  }
});
onBeforeUnmount(() => {
  clearTimeout(keyboardTimer);
  motion?.destroy();
});

function pointerDown(event: PointerEvent) {
  if (props.disabled || event.button !== 0 || !event.isPrimary) return;
  dragging = true;
  motion?.setRaised(true);
  slider.value?.setPointerCapture?.(event.pointerId);
}

function release() {
  dragging = false;
  clearTimeout(keyboardTimer);
  keyboardTimer = undefined;
  motion?.setRaised(false);
}

function change(event: Event) {
  const value = (event.target as HTMLInputElement).valueAsNumber;
  if (!props.disabled && Number.isFinite(value)) model.value = value;
}

async function edit() {
  if (props.disabled) return;
  release();
  draft.value = model.value;
  editing.value = true;
  await nextTick();
  exact.value?.focus();
  exact.value?.select();
}

function keydown(event: KeyboardEvent) {
  if (event.key === "Enter" || event.key === "F2") {
    event.preventDefault();
    void edit();
  } else if (["Home", "End", "PageUp", "PageDown", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) {
    motion?.setRaised(true);
    clearTimeout(keyboardTimer);
    keyboardTimer = setTimeout(release, 450);
  }
}

function dismiss() {
  editing.value = false;
  slider.value?.focus();
}

function leaveEditor(event: FocusEvent) {
  const form = event.currentTarget;
  const next = event.relatedTarget;
  if (form instanceof HTMLElement && (!(next instanceof Node) || !form.contains(next))) editing.value = false;
}

function submit() {
  const proposed = exact.value?.valueAsNumber;
  if (proposed === undefined || !Number.isFinite(proposed) || props.disabled) return;
  // The range covers the practical editing interval. Old workflow values and
  // deliberate numeric entries may still use the full backend range.
  model.value = Math.max(props.min, Math.min(props.exactMax, +format(proposed)));
  dismiss();
}
</script>

<template>
  <div class="fil-ks-jelly" :class="{ 'is-disabled': disabled }" :title="title">
    <span class="fil-ks-caption">{{ label }}</span>
    <div class="fil-ks-jelly-track">
      <div ref="rail" class="fil-ks-jelly-rail" :style="{ '--position': position + '%' }" aria-hidden="true">
        <span class="fil-ks-jelly-fill"></span>
        <span class="fil-ks-jelly-marker">
          <span ref="shape" class="fil-ks-jelly-shape" :class="{ 'is-initial': !ready }"></span>
          <span ref="readout" class="fil-ks-jelly-readout fil-jelly__number"><span>{{ format(model) }}</span></span>
        </span>
      </div>
      <input ref="slider" type="range" :aria-label="label" :aria-valuetext="format(model)"
        :disabled="disabled" :min="min" :max="max" :step="step" :value="sliderValue"
        @input="change" @pointerdown.stop="pointerDown" @pointerup="release" @pointercancel="release"
        @lostpointercapture="release" @blur="release" @keydown.stop="keydown" @dblclick.stop="edit">
      <form v-if="editing" class="fil-ks-jelly-edit" @submit.prevent="submit" @pointerdown.stop
        @keydown.stop.esc.prevent="dismiss" @focusout="leaveEditor">
        <input ref="exact" v-model="draft" type="number" :min="min" :max="exactMax" :step="step"
          :aria-label="'Exact ' + label" required>
        <button type="submit" :aria-label="'Apply ' + label">✓</button>
      </form>
    </div>
  </div>
</template>

<style scoped>
.fil-ks-jelly {
  display: grid;
  min-height: 28px;
  grid-template-columns: var(--fil-ks-label) minmax(0, 1fr);
  align-items: center;
}
.fil-ks-jelly.is-disabled { opacity: .5; }
.fil-ks-caption { color: var(--fil-ks-muted); }
.fil-ks-jelly-track { height: 28px; position: relative; }
.fil-ks-jelly-track:has(input:active) { z-index: 3; }
.fil-ks-jelly-rail {
  position: absolute;
  height: 4px;
  inset: calc(50% - 2px) 13px auto;
  border-radius: 4px;
  background: var(--fil-ui-line);
  pointer-events: none;
}
.fil-ks-jelly-fill {
  position: absolute;
  inset: 0 auto 0 0;
  width: var(--position);
  border-radius: inherit;
  background: var(--fil-ks-accent);
}
.fil-ks-jelly-marker {
  position: absolute;
  top: 50%;
  left: calc(var(--position) + var(--thumb-offset, 0px));
}
.fil-ks-jelly-shape {
  position: absolute;
  width: 128px;
  height: 70px;
  left: calc(0px - var(--shape-x, 64px));
  top: calc(0px - var(--shape-y, 54px));
  background: var(--fil-ks-accent);
}
.fil-ks-jelly-shape.is-initial {
  width: 26px;
  height: 26px;
  left: -13px;
  top: -13px;
  border-radius: 50%;
}
.fil-ks-jelly-readout {
  position: absolute;
  color: #121212;
  font: 700 11px/1 system-ui, sans-serif;
  font-variant-numeric: tabular-nums;
  transform: translate(-50%, -50%);
}
.fil-ks-jelly-readout > :deep([data-tight]) { font-size: 9px; }
input[type=range] {
  appearance: none;
  position: absolute;
  inset: 0;
  width: 100%;
  margin: 0;
  background: transparent;
  cursor: ew-resize;
  touch-action: none;
}
input[type=range]::-webkit-slider-thumb { appearance: none; width: 26px; height: 26px; }
input[type=range]::-moz-range-thumb { opacity: 0; width: 26px; height: 26px; }
input[type=range]:focus-visible { outline: 1px solid var(--fil-ks-accent); outline-offset: 1px; border-radius: 4px; }
input[type=range]:disabled { cursor: default; }
.fil-ks-jelly-edit {
  position: absolute;
  z-index: 4;
  inset: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 24px;
  align-items: stretch;
  background: var(--fil-ui-panelAlt);
  border-radius: 5px;
}
.fil-ks-jelly-edit > * { color: inherit; background: transparent; border: 0; }
.fil-ks-jelly-edit input { padding-inline: 8px; appearance: textfield; }
.fil-ks-jelly-edit button { color: var(--fil-ks-accent); cursor: pointer; }
</style>
