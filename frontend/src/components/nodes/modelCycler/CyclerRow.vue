<script setup lang="ts">
/**
 * One model in the queue: artwork, identity, grip, info and switch.
 *
 * Remove and reordering live in the row's right-click menu — a queue is read
 * far more often than it is edited, and the name is what it is read by. Only
 * the grip is draggable, so a click anywhere else still reaches the picker.
 */
import { computed } from "vue";
import { FilComboBox, FilIcon, FilToggle, type FilComboOption } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { usePanelText } from "@/composables/usePanelText";
import LoraArt from "@/ui/lora/LoraArt.vue";
import { thumbnailSize, type CyclerPreferences } from "./preferences";
import type { ModelItem } from "./types";

const props = defineProps<{
  item: ModelItem;
  index: number;
  sizeBytes?: number;
  /** The label the row shows: the file's own name, grown back only if it clashes. */
  displayName: string;
  options: FilComboOption[];
  previewMode: "diffusion_models" | "checkpoints";
  preferences: CyclerPreferences;
  lastRun: boolean;
  missing: boolean;
  /** Dragging is off while a filter hides rows: the drop target would lie. */
  draggable: boolean;
  dragging: boolean;
  dragOver: boolean;
  dragOverAbove: boolean;
  dragOverBelow: boolean;
}>();

defineEmits<{
  menu: [event: MouseEvent];
  info: [];
  "drag-start": [event: DragEvent];
  "drag-over": [event: DragEvent];
  "drag-leave": [];
  drop: [event: DragEvent];
  "drag-end": [];
  "update:name": [name: string];
  "update:enabled": [enabled: boolean];
  "close-picker": [];
}>();

const { t } = useI18n();
const tr = usePanelText();
const artPrefs = computed(() => ({
  numbers: false,
  zoom: props.preferences.zoom,
  zoomSize: props.preferences.zoomSize,
}));
const ordinal = computed(() => String(props.index + 1).padStart(2, "0"));
const metadata = computed(() => {
  const parts = props.item.name.replaceAll("\\", "/").split("/");
  const file = parts.pop() ?? "";
  if (!file) return ordinal.value;
  const folder = parts.join(" / ") || (props.previewMode === "checkpoints"
    ? t("cycler_source_checkpoints", "Checkpoints")
    : t("cycler_source_diffusion", "Diffusion Models"));
  const dot = file.lastIndexOf(".");
  const extension = dot > 0 ? file.slice(dot + 1) : "";
  const size = props.sizeBytes === undefined ? "" : `${(props.sizeBytes / 2 ** 30).toFixed(2)} GiB`;
  return [
    ordinal.value,
    props.preferences.showFolder ? folder : "",
    extension,
    props.preferences.showSize ? size : "",
  ].filter(Boolean).join("   /   ");
});
</script>

<template>
  <div
    class="fil-cycler-row"
    :style="{ '--cycler-thumb': thumbnailSize(preferences.view, preferences.thumb) + 'px' }"
    :class="{
      'is-compact': preferences.view === 'compact',
      'is-last-run': lastRun,
      disabled: !item.enabled,
      isDragging: dragging,
      isDragOver: dragOver,
      dragOverAbove,
      dragOverBelow,
    }"
    @contextmenu.prevent.stop="$emit('menu', $event)"
    @dragover="$emit('drag-over', $event)"
    @dragleave="$emit('drag-leave')"
    @drop="$emit('drop', $event)"
    @dragend="$emit('drag-end')"
  >
    <LoraArt :index="index + 1" :name="item.name" :prefs="artPrefs" :mode="previewMode" />

    <div
      class="fil-drag-handle"
      :title="t('cycler_row_drag', 'Drag to reorder the model')"
      :draggable="draggable"
      @dragstart="$emit('drag-start', $event)"
    >
      <FilIcon name="grip" :size="12" />
    </div>

    <button
      class="fil-row-info-btn"
      :title="t('cycler_row_info', 'Model information')"
      :aria-label="t('cycler_row_info', 'Model information')"
      @mousedown.stop
      @click.stop="$emit('info')"
    >
      <FilIcon name="info" :size="14" />
    </button>

    <span
      v-if="missing"
      class="fil-missing-badge"
      :title="t('cycler_row_missing', 'Model file is missing or unavailable')"
    >
      <FilIcon name="warning" :size="13" />
    </span>

    <div class="fil-cycler-select-wrap" :title="item.name || t('cycler_select_model', 'Select model...')">
      <FilComboBox
        :model-value="item.name"
        :options="options"
        :searchable="true"
        :auto-open="item.autoOpen"
        :trigger-label="displayName"
        :title="item.name"
        browse-folders
        :preview-selected-on-hover="preferences.zoom === 'hover'"
        :preview-mode="previewMode"
        :placeholder="t('cycler_select_model', 'Select model...')"
        @close="$emit('close-picker')"
        @update:model-value="(val: string) => $emit('update:name', val)"
      />
    </div>

    <div class="fil-cycler-meta">
      <span class="fil-cycler-row-detail" :title="metadata">{{ metadata }}</span>
      <span v-if="lastRun" class="fil-cycler-row-status">{{ tr('Last run', 'Последний запуск') }}</span>
    </div>

    <FilToggle
      :model-value="item.enabled ? 'ON' : 'OFF'"
      bare
      @update:model-value="(v: string) => $emit('update:enabled', v === 'ON')"
    />
  </div>
</template>

<style scoped>
.fil-cycler-row {
  display: grid;
  grid-template-columns: var(--cycler-thumb) minmax(0, 1fr) 25px 24px 36px;
  grid-template-rows: 28px minmax(20px, 1fr);
  align-items: center;
  column-gap: 5px;
  min-width: 0;
  min-height: calc(var(--cycler-thumb) + 12px);
  box-sizing: border-box;
  background: var(--fil-surface-1);
  border: 1px solid var(--fil-border);
  border-radius: 9px;
  padding: 5px 7px;
  position: relative;
  transition: transform 0.2s cubic-bezier(0.25, 1, 0.5, 1),
              box-shadow 0.2s ease,
              border-color 0.2s ease,
              opacity 0.2s ease;
}

.fil-cycler-row.is-compact {
  grid-template-columns: var(--cycler-thumb) minmax(0, 1fr) 19px 19px 33px;
  grid-template-rows: 22px minmax(12px, 1fr);
  min-height: calc(var(--cycler-thumb) + 6px);
  padding: 2px 5px;
  column-gap: 3px;
  border-radius: 6px;
}

.fil-cycler-row.disabled {
  background: #191b1a;
}

.fil-cycler-row.disabled :is(.fil-cycler-select-wrap, .fil-cycler-row-detail),
.fil-cycler-row.disabled :deep(.studio-art) {
  filter: grayscale(1);
  opacity: 0.58;
}

.fil-cycler-row:hover:not(.isDragOver) {
  border-color: #626c65;
}

.fil-cycler-row.is-last-run {
  background: color-mix(in srgb, var(--fil-accent) 9%, var(--fil-surface-1));
  border-color: color-mix(in srgb, var(--fil-accent) 64%, var(--fil-border));
  box-shadow: inset 3px 0 var(--fil-accent);
}

.fil-cycler-row :deep(.studio-art) {
  grid-area: 1 / 1 / 3 / 2;
  width: 100%;
  height: var(--cycler-thumb);
  min-width: 0;
  min-height: 0;
  border-radius: 5px;
}

.is-compact .fil-cycler-meta {
  line-height: 14px;
  font-size: 10px;
}

.is-compact .fil-missing-badge {
  top: 4px;
  left: 6px;
}

.fil-cycler-meta {
  grid-area: 2 / 2 / 3 / 6;
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding-left: 6px;
  font-size: 11px;
  line-height: 21px;
  font-variant-numeric: tabular-nums;
  color: #b1bbb4;
}

.fil-cycler-row-detail {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: pre;
}

.fil-cycler-row-status {
  order: -1;
  flex: none;
  padding-inline: 5px;
  border-radius: 4px;
  background: var(--fil-accent);
  color: var(--fil-accent-ink);
  font-size: 10px;
  font-weight: 700;
  line-height: 14px;
}

.fil-cycler-row.isDragging {
  opacity: 0.45;
  transform: scale(0.98) translateY(-2px);
  border: 1.5px dashed var(--fil-accent, #a855f7);
  background: color-mix(in srgb, var(--fil-accent) 15%, var(--fil-surface-1));
  box-shadow: 0 8px 20px color-mix(in srgb, var(--fil-accent) 35%, transparent);
}

.fil-cycler-row.isDragOver {
  border-color: var(--fil-accent, #00f0ff);
  box-shadow: 0 0 14px color-mix(in srgb, var(--fil-accent, #00f0ff) 60%, transparent);
}

.fil-cycler-row.dragOverAbove::before,
.fil-cycler-row.dragOverBelow::after {
  content: "";
  position: absolute;
  left: 4px;
  right: 4px;
  height: 3px;
  background: var(--fil-accent, #00f0ff);
  border-radius: 999px;
  box-shadow: 0 0 10px var(--fil-accent, #00f0ff), 0 0 20px var(--fil-accent, #00f0ff);
  animation: pulseSnapLine 0.6s infinite alternate;
  z-index: 20;
}

.fil-cycler-row.dragOverAbove::before {
  top: -4px;
}

.fil-cycler-row.dragOverBelow::after {
  bottom: -4px;
}

@keyframes pulseSnapLine {
  from { opacity: 0.6; box-shadow: 0 0 4px var(--fil-accent, #00f0ff); }
  to { opacity: 1; box-shadow: 0 0 12px var(--fil-accent, #00f0ff); }
}

.fil-drag-handle {
  grid-area: 1 / 3;
  cursor: grab;
  color: var(--fil-muted);
  font-size: 11px;
  letter-spacing: -1px;
  padding: 2px 4px;
  border-radius: 4px;
  user-select: none;
  display: flex;
  align-items: center;
  justify-content: center;
  opacity: 0.7;
  transition: all 0.15s ease-in-out;
}

.fil-drag-handle:hover {
  opacity: 1;
  color: var(--fil-accent, #00f0ff);
  background: color-mix(in srgb, var(--fil-accent) 20%, transparent);
  transform: scale(1.25);
  box-shadow: 0 0 8px color-mix(in srgb, var(--fil-accent) 40%, transparent);
}

.fil-drag-handle:active {
  cursor: grabbing;
  transform: scale(1.1);
  color: var(--fil-accent, #a855f7);
}

.fil-row-info-btn {
  grid-area: 1 / 4;
  background: transparent;
  border: none;
  color: var(--fil-muted);
  cursor: pointer;
  font-size: 12px;
  line-height: 1;
  padding: 2px 4px;
  border-radius: 3px;
  transition: color 0.1s, background 0.1s;
}

.fil-row-info-btn:hover {
  color: var(--fil-accent, #a855f7);
  background: var(--fil-surface-2);
}

.fil-missing-badge {
  position: absolute;
  left: 8px;
  top: 7px;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  color: var(--fil-warning, #f59e0b);
  cursor: help;
  user-select: none;
  flex-shrink: 0;
}

.fil-cycler-select-wrap {
  grid-area: 1 / 2;
  min-width: 0;
  padding-left: 4px;
}

.fil-cycler-select-wrap :deep(.fil-combo) {
  width: 100%;
}

/* The name is what a queue is read by, so it gets the room the removed cross
   and the shorter labels gave back — two steps up from the widget's own 12px,
   and lined up on the left so the eye runs down the starts. */
.fil-cycler-select-wrap :deep(.fil-combo-trigger) {
  width: 100%;
  padding: 0 2px;
  gap: 6px;
  border: 0;
  background: transparent;
  font-size: 13px;
  font-weight: 650;
  justify-content: flex-start;
  text-align: left;
}

.fil-cycler-select-wrap :deep(.fil-combo-trigger:hover) {
  color: var(--fil-accent-text);
}

.fil-cycler-select-wrap :deep(.fil-combo-trigger-label) {
  flex: 0 1 auto;
  text-align: left;
}

/* The switch is a target, not a label — two thirds of its stock size still
   takes a click comfortably and hands the name another dozen pixels. */
.fil-cycler-row :deep(.fil-w-toggle) {
  grid-area: 1 / 5;
  transform: scale(0.82);
  transform-origin: right center;
  flex: none;
}
</style>
