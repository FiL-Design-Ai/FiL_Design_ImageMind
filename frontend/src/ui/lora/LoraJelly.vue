<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { createSallyJellyMotion, type JellyMotion } from "@/ui/jelly/jelly-sally-motion.js";
import { widgetMotionPreference } from "@/ui/jelly/widget-motion.js";

const props = defineProps<{
  label: string;
  disabled?: boolean;
  prefs: { min: number; max: number; step: number; fine: number; exact: boolean; reset: boolean; wheel: boolean };
  defaultValue: number;
}>();
const model = defineModel<number>({ required: true });
const rail = ref<HTMLElement>();
const shape = ref<HTMLElement>();
const readout = ref<HTMLElement>();
const slider = ref<HTMLInputElement>();
const ready = ref(false);
const exactMin = -10;
const exactMax = 10;

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
const sliderValue = computed(() => clamp(model.value, props.prefs.min, props.prefs.max));
const span = computed(() => props.prefs.max - props.prefs.min);
const percentage = (value: number) => 100 * (clamp(value, props.prefs.min, props.prefs.max) - props.prefs.min) / span.value;
const position = computed(() => percentage(model.value));
const zero = computed(() => percentage(0));
const displayZero = computed(() => props.prefs.min <= 0 && props.prefs.max >= 0);
const format = (value: number) => value.toFixed(2);
const stepFor = (event: { shiftKey: boolean }) => event.shiftKey ? props.prefs.fine : props.prefs.step;
const round = (value: number) => +value.toFixed(10);

let motion: JellyMotion | undefined;
let drag: { pointerId: number; startX: number; startValue: number; fine: boolean } | undefined;
onMounted(() => {
  if (!rail.value || !shape.value || !readout.value || !slider.value) return;
  motion = createSallyJellyMotion(rail.value, shape.value, readout.value,
    () => format(model.value), widgetMotionPreference(rail.value, true));
  motion.setValue(position.value);
  ready.value = true;
});
watch([model, position], ([, target], [, previous]) => {
  if (drag) motion?.move(target - previous, (rail.value?.clientWidth ?? 0) / 100);
  motion?.setValue(target);
});
watch(() => props.disabled, (disabled) => { if (disabled) release(); });
onBeforeUnmount(() => motion?.destroy());

function updateRange(value: number) {
  model.value = clamp(round(value), props.prefs.min, props.prefs.max);
}

function change(event: Event) {
  const { valueAsNumber } = event.target as HTMLInputElement;
  if (!props.disabled && Number.isFinite(valueAsNumber)) updateRange(valueAsNumber);
}

function move(event: PointerEvent) {
  if (props.disabled || !drag || drag.pointerId !== event.pointerId || !rail.value) return;
  const { left, width } = rail.value.getBoundingClientRect();
  if (!width) return;
  if (drag.fine !== event.shiftKey) {
    drag.startX = event.clientX;
    drag.startValue = sliderValue.value;
    drag.fine = event.shiftKey;
  }
  const step = stepFor(event);
  if (event.shiftKey) {
    const change = (event.clientX - drag.startX) * span.value / width * step / props.prefs.step;
    updateRange(drag.startValue + Math.round(change / step) * step);
  } else {
    const ratio = clamp((event.clientX - left) / width, 0, 1);
    if (ratio === 0 || ratio === 1) updateRange(ratio === 0 ? props.prefs.min : props.prefs.max);
    else updateRange(Math.round((props.prefs.min + ratio * span.value) / step) * step);
  }
}

function press(event: PointerEvent) {
  if (props.disabled || event.button !== 0 || !event.isPrimary) return;
  slider.value?.focus({ preventScroll: true });
  slider.value?.setPointerCapture?.(event.pointerId);
  drag = { pointerId: event.pointerId, startX: event.clientX, startValue: sliderValue.value, fine: event.shiftKey };
  motion?.setRaised(true);
  move(event);
}

function release(event?: PointerEvent) {
  if (!drag || (event && drag.pointerId !== event.pointerId)) return;
  const { pointerId } = drag;
  drag = undefined;
  if (slider.value?.hasPointerCapture(pointerId)) slider.value.releasePointerCapture(pointerId);
  motion?.setRaised(false);
}

function slideKey(event: KeyboardEvent) {
  if (props.disabled) return;
  const step = stepFor(event);
  let next: number;
  switch (event.key) {
    case "Home": next = props.prefs.min; break;
    case "End": next = props.prefs.max; break;
    case "ArrowUp":
    case "ArrowRight": next = sliderValue.value + step; break;
    case "ArrowDown":
    case "ArrowLeft": next = sliderValue.value - step; break;
    case "PageUp": next = sliderValue.value + step * 10; break;
    case "PageDown": next = sliderValue.value - step * 10; break;
    default: return;
  }
  event.preventDefault();
  updateRange(next);
}

function wheel(event: WheelEvent) {
  if (props.disabled || !props.prefs.wheel || !event.ctrlKey || !event.deltaY) return;
  event.preventDefault();
  event.stopPropagation();
  updateRange(sliderValue.value - Math.sign(event.deltaY) * stepFor(event));
}

function reset() {
  if (!props.disabled && props.prefs.reset) model.value = props.defaultValue;
}

function bump(direction: number, event: MouseEvent | KeyboardEvent) {
  if (props.disabled) return;
  const next = clamp(round(model.value + direction * stepFor(event)), exactMin, exactMax);
  model.value = next;
  return next;
}

function exactChange(event: Event) {
  const input = event.target as HTMLInputElement;
  const next = !props.disabled && Number.isFinite(input.valueAsNumber)
    ? clamp(input.valueAsNumber, exactMin, exactMax)
    : model.value;
  input.value = String(next);
  model.value = next;
}

function exactKey(event: KeyboardEvent) {
  const input = event.currentTarget as HTMLInputElement;
  switch (event.key) {
    case "Escape": input.value = String(model.value); input.blur(); break;
    case "Enter": exactChange(event); input.blur(); break;
    case "ArrowUp":
    case "ArrowDown":
      input.value = String(bump(event.key === "ArrowUp" ? 1 : -1, event) ?? model.value);
      break;
    default: return;
  }
  event.preventDefault();
}
</script>

<template>
  <div class="lora-jelly" :class="{ 'is-disabled': disabled }" @pointerdown.stop @mousedown.stop @click.stop>
    <span class="lora-jelly-caption">{{ label }}</span>
    <div class="lora-jelly-track" @wheel="wheel">
      <div ref="rail" class="lora-jelly-rail" aria-hidden="true" :style="{
        '--position': position + '%', '--zero': zero + '%',
        '--fill-start': Math.min(position, zero) + '%', '--fill-width': Math.abs(position - zero) + '%',
      }">
        <span class="lora-jelly-fill"></span>
        <span v-if="displayZero" class="lora-jelly-zero"></span>
        <span class="lora-jelly-marker">
          <span ref="shape" class="lora-jelly-shape" :class="{ 'is-initial': !ready }"></span>
          <span ref="readout" class="lora-jelly-readout"><span>{{ format(model) }}</span></span>
        </span>
      </div>
      <input ref="slider" type="range" :aria-label="label" :aria-valuetext="String(model)"
        :min="prefs.min" :max="prefs.max" step="any" :value="sliderValue" :disabled="disabled"
        @input="change" @pointerdown.prevent="press" @pointermove="move" @pointerup="release" @pointercancel="release"
        @lostpointercapture="release" @keydown.stop="slideKey" @dblclick.stop="reset">
    </div>
    <div v-if="prefs.exact" class="lora-jelly-exact" @keydown.stop @dblclick.stop>
      <button type="button" :disabled="disabled" :aria-label="'Decrease ' + label" @click="bump(-1, $event)">−</button>
      <input type="number" step="any" :min="exactMin" :max="exactMax" :value="model" :disabled="disabled"
        :aria-label="'Exact ' + label" @blur="exactChange" @keydown="exactKey">
      <button type="button" :disabled="disabled" :aria-label="'Increase ' + label" @click="bump(1, $event)">+</button>
    </div>
  </div>
</template>

<style scoped>
.lora-jelly {
  --lora-jelly-accent: var(--fil-ui-accent, #a5ff12);
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr) auto;
  align-items: center;
  gap: 6px;
  min-height: 30px;
}
.lora-jelly.is-disabled {
  --lora-jelly-accent: var(--fil-ui-muted, #aaa);
  opacity: .58;
}
.lora-jelly.is-disabled .lora-jelly-shape { filter: grayscale(1); }
.lora-jelly-caption {
  color: var(--fil-ui-muted, #b2b9b4);
  font: 650 9px/1 system-ui, sans-serif;
}
.lora-jelly-track { position: relative; min-width: 0; height: 28px; }
.lora-jelly-track:has(input:active) { z-index: 3; }
.lora-jelly-rail {
  position: absolute;
  inset: calc(50% - 2px) 13px auto;
  height: 4px;
  border-radius: 4px;
  background: var(--fil-ui-line, #49504c);
  pointer-events: none;
}
.lora-jelly-fill {
  position: absolute;
  inset: 0 auto 0 var(--fill-start);
  width: var(--fill-width);
  border-radius: inherit;
  background: var(--lora-jelly-accent);
}
.lora-jelly-zero {
  position: absolute;
  top: -2px;
  left: var(--zero);
  height: 8px;
  width: 1px;
  background: var(--fil-ui-muted, #b2b9b4);
}
.lora-jelly-marker {
  position: absolute;
  top: 50%;
  left: clamp(0px, calc(var(--position) + var(--thumb-offset, 0px)), 100%);
}
.lora-jelly-shape {
  position: absolute;
  inset: calc(0px - var(--shape-y, 54px)) auto auto calc(0px - var(--shape-x, 64px));
  width: 128px;
  height: 70px;
  background: var(--lora-jelly-accent);
}
.lora-jelly-shape.is-initial {
  inset: -13px auto auto -13px;
  width: 26px;
  height: 26px;
  border-radius: 50%;
}
.lora-jelly-readout {
  position: absolute;
  color: #141810;
  font: 750 11px/1 system-ui, sans-serif;
  font-variant-numeric: tabular-nums;
  transform: translate(-50%, -50%);
}
.lora-jelly-readout > :deep([data-tight]) { font-size: 9px; }
.lora-jelly-track input {
  position: absolute;
  inset: 0;
  width: 100%;
  margin: 0;
  opacity: 0;
  cursor: ew-resize;
  touch-action: none;
}
.lora-jelly-track:has(input:focus-visible) {
  outline: 1px solid var(--lora-jelly-accent);
  border-radius: 4px;
}
.lora-jelly-track input:disabled { cursor: default; }
.lora-jelly-exact {
  display: grid;
  grid-template-columns: 17px 41px 17px;
  height: 24px;
  border-radius: 5px;
  background: var(--fil-ui-panelAlt, #131615);
}
.lora-jelly-exact > * {
  min-width: 0;
  padding: 0;
  border: 0;
  border-radius: 3px;
  background: transparent;
  color: inherit;
  text-align: center;
}
.lora-jelly-exact button { color: var(--fil-ui-muted, #b2b9b4); }
.lora-jelly-exact button:enabled { cursor: pointer; }
.lora-jelly-exact button:enabled:hover { color: var(--lora-jelly-accent); }
.lora-jelly-exact input {
  appearance: textfield;
  font: 650 11px/1 ui-monospace, monospace;
}
.lora-jelly-exact input::-webkit-inner-spin-button { appearance: none; }
</style>
