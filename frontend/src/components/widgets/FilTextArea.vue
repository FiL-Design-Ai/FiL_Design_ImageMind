<script setup lang="ts">
/**
 * Multi-line text field — the textarea counterpart of FilTextInput.
 * Supports an optional floating toolbar with Copy, Paste, Clear and word/character stats,
 * and an interactive Cyber Grip resize handle with node-sync and auto-reset.
 */
import { ref, computed, inject } from "vue";
import FilIcon from "./FilIcon.vue";
import type { IconName } from "@/composables/icons";
import { useI18n } from "@/composables/useI18n";
import { toast } from "@/stores/toastStore";
import type { FilNodeContext } from "./FilNodeShell.vue";

const props = withDefaults(
  defineProps<{
    label?: string;
    title?: string;
    placeholder?: string;
    rows?: number;
    disabled?: boolean;
    readonly?: boolean;
    /** Value is driven by a connected input socket — dashed, dimmed, read-only. */
    linked?: boolean;
    /** Optional glyph shown before the label. */
    icon?: IconName;
    /** Show floating toolbar (Copy / Paste / Clear + Stats) on hover/focus. */
    toolbar?: boolean;
    /** Enable interactive resize grip (Cyber Grip). Default: true. */
    resizable?: boolean;
  }>(),
  { rows: 2, toolbar: false, resizable: true },
);

const emit = defineEmits<{
  (e: "clear"): void;
  (e: "paste", text: string): void;
  (e: "copy", text: string): void;
}>();

const { t } = useI18n();
const modelValue = defineModel<string>({ required: true });

const nodeContext = inject<FilNodeContext | null>("filNodeContext", null);

const textareaRef = ref<HTMLTextAreaElement | null>(null);
const customHeight = ref<number | null>(null);
const isDragging = ref(false);

const copied = ref(false);
let copiedTimer: ReturnType<typeof setTimeout> | null = null;

const wordCount = computed(() => {
  const v = (modelValue.value ?? "").trim();
  return v ? v.split(/\s+/).length : 0;
});
const charCount = computed(() => (modelValue.value ?? "").length);

async function onCopy() {
  if (!modelValue.value) return;
  try {
    await navigator.clipboard.writeText(modelValue.value);
    copied.value = true;
    if (copiedTimer) clearTimeout(copiedTimer);
    copiedTimer = setTimeout(() => {
      copied.value = false;
    }, 1500);
    emit("copy", modelValue.value);
  } catch (err) {
    toast.error(String((err as Error)?.message ?? err));
  }
}

async function onPaste() {
  if (props.disabled || props.readonly || props.linked) return;
  try {
    const clipText = await navigator.clipboard.readText();
    if (clipText) {
      modelValue.value = clipText;
      emit("paste", clipText);
    }
  } catch (err) {
    toast.error(String((err as Error)?.message ?? err));
  }
}

function onClear() {
  if (props.disabled || props.readonly || props.linked || !modelValue.value) return;
  modelValue.value = "";
  emit("clear");
}

let startY = 0;
let startHeight = 0;

function getCanvasScale(): number {
  const win = window as unknown as {
    app?: { canvas?: { ds?: { scale: number } } };
    litegraph?: { canvas?: { ds?: { scale: number } } };
  };
  return win.app?.canvas?.ds?.scale || win.litegraph?.canvas?.ds?.scale || 1;
}

function onGripPointerDown(e: PointerEvent) {
  if (e.button !== 0) return;
  e.preventDefault();
  e.stopPropagation();

  const target = e.currentTarget as HTMLElement;
  try {
    target.setPointerCapture(e.pointerId);
  } catch {
    // ignore
  }

  const ta = textareaRef.value;
  if (!ta) return;

  const scale = getCanvasScale();
  const rect = ta.getBoundingClientRect();
  startY = e.clientY;
  startHeight = rect.height / scale;

  isDragging.value = true;
}

function onGripPointerMove(e: PointerEvent) {
  if (!isDragging.value) return;
  if (!(e.buttons & 1)) {
    stopDrag(e);
    return;
  }
  const ta = textareaRef.value;
  if (!ta) return;

  const scale = getCanvasScale();
  const deltaScreenY = e.clientY - startY;
  const deltaCanvasY = deltaScreenY / scale;

  const minHeight = 36;
  const targetH = Math.max(minHeight, Math.round(startHeight + deltaCanvasY));
  const prevH = customHeight.value ?? startHeight;
  const stepDelta = targetH - prevH;

  if (Math.abs(stepDelta) >= 1) {
    customHeight.value = targetH;
    nodeContext?.resizeNodeHeight(stepDelta);
  }
}

function stopDrag(e: PointerEvent) {
  if (!isDragging.value) return;
  isDragging.value = false;
  try {
    (e.currentTarget as HTMLElement)?.releasePointerCapture(e.pointerId);
  } catch {
    // already released
  }
}

function onGripDblClick(e: MouseEvent) {
  e.preventDefault();
  e.stopPropagation();
  if (customHeight.value != null && textareaRef.value) {
    const currentH = customHeight.value;
    customHeight.value = null;
    const defaultH = Math.max(36, (props.rows || 2) * 20 + 16);
    const delta = defaultH - currentH;
    nodeContext?.resizeNodeHeight(delta);
  }
}

const customStyle = computed(() => {
  if (customHeight.value == null) return undefined;
  return {
    height: `${customHeight.value}px`,
    minHeight: `${customHeight.value}px`,
    flex: "none",
  };
});

defineExpose({
  textarea: textareaRef,
  customHeight,
});
</script>

<template>
  <div v-if="label" class="fil-w-textarea-row" :title="title">
    <label class="fil-w-textarea-label">
      <FilIcon v-if="icon" :name="icon" :size="12" />{{ label }}
    </label>
    <div class="fil-w-textarea-box">
      <textarea
        ref="textareaRef"
        v-model="modelValue"
        class="fil-w-textarea"
        :class="{ 'has-toolbar': toolbar, 'is-linked': linked }"
        :style="customStyle"
        :placeholder="placeholder"
        :rows="rows"
        :disabled="disabled"
        :readonly="readonly || linked"
      />
      <div v-if="toolbar" class="fil-w-floating-toolbar">
        <div class="fil-w-tools-left">
          <button
            type="button"
            class="fil-w-tool-btn"
            :disabled="!modelValue"
            :title="t('ta_copy_tt', 'Copy text to clipboard')"
            @click.stop="onCopy"
          >
            <FilIcon :name="copied ? 'check' : 'copy'" :size="11" />
          </button>
          <button
            v-if="!linked && !readonly"
            type="button"
            class="fil-w-tool-btn"
            :disabled="disabled"
            :title="t('ta_paste_tt', 'Paste text from clipboard')"
            @click.stop="onPaste"
          >
            <FilIcon name="paste" :size="11" />
          </button>
          <button
            v-if="!linked && !readonly"
            type="button"
            class="fil-w-tool-btn is-danger"
            :disabled="disabled || !modelValue"
            :title="t('ta_clear_tt', 'Clear text (can be undone)')"
            @click.stop="onClear"
          >
            <FilIcon name="trash" :size="11" />
          </button>
        </div>
        <div class="fil-w-tools-right">
          {{ wordCount }} {{ t('ta_words', 'w') }} · {{ charCount }} {{ t('ta_chars', 'c') }}
        </div>
      </div>
      <div
        v-if="resizable"
        class="fil-w-resize-grip"
        :class="{ 'is-dragging': isDragging }"
        :title="t('ta_resize_tt', 'Drag to resize height · Double-click to reset')"
        @pointerdown="onGripPointerDown"
        @pointermove="onGripPointerMove"
        @pointerup="stopDrag"
        @pointercancel="stopDrag"
        @lostpointercapture="stopDrag"
        @dblclick="onGripDblClick"
      >
        <div class="fil-w-grip-track">
          <span class="fil-w-grip-notch" />
          <span class="fil-w-grip-notch" />
          <span class="fil-w-grip-notch" />
        </div>
      </div>
    </div>
  </div>

  <textarea
    v-else-if="!resizable && !toolbar"
    ref="textareaRef"
    v-model="modelValue"
    class="fil-w-textarea"
    :class="{ 'is-linked': linked }"
    :title="title"
    :placeholder="placeholder"
    :rows="rows"
    :disabled="disabled"
    :readonly="readonly || linked"
  />

  <div v-else class="fil-w-textarea-box" :title="title">
    <textarea
      ref="textareaRef"
      v-model="modelValue"
      class="fil-w-textarea"
      :class="{ 'has-toolbar': toolbar, 'is-linked': linked }"
      :style="customStyle"
      :placeholder="placeholder"
      :rows="rows"
      :disabled="disabled"
      :readonly="readonly || linked"
    />
    <div v-if="toolbar" class="fil-w-floating-toolbar">
      <div class="fil-w-tools-left">
        <button
          type="button"
          class="fil-w-tool-btn"
          :disabled="!modelValue"
          :title="t('ta_copy_tt', 'Copy text to clipboard')"
          @click.stop="onCopy"
        >
          <FilIcon :name="copied ? 'check' : 'copy'" :size="11" />
        </button>
        <button
          v-if="!linked && !readonly"
          type="button"
          class="fil-w-tool-btn"
          :disabled="disabled"
          :title="t('ta_paste_tt', 'Paste text from clipboard')"
          @click.stop="onPaste"
        >
          <FilIcon name="paste" :size="11" />
        </button>
        <button
          v-if="!linked && !readonly"
          type="button"
          class="fil-w-tool-btn is-danger"
          :disabled="disabled || !modelValue"
          :title="t('ta_clear_tt', 'Clear text (can be undone)')"
          @click.stop="onClear"
        >
          <FilIcon name="trash" :size="11" />
        </button>
      </div>
      <div class="fil-w-tools-right">
        {{ wordCount }} {{ t('ta_words', 'w') }} · {{ charCount }} {{ t('ta_chars', 'c') }}
      </div>
    </div>
    <div
      v-if="resizable"
      class="fil-w-resize-grip"
      :class="{ 'is-dragging': isDragging }"
      :title="t('ta_resize_tt', 'Drag to resize height · Double-click to reset')"
      @pointerdown="onGripPointerDown"
      @pointermove="onGripPointerMove"
      @pointerup="stopDrag"
      @pointercancel="stopDrag"
      @lostpointercapture="stopDrag"
      @dblclick="onGripDblClick"
    >
      <div class="fil-w-grip-track">
        <span class="fil-w-grip-notch" />
        <span class="fil-w-grip-notch" />
        <span class="fil-w-grip-notch" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.fil-w-textarea-row {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  width: 100%;
}
.fil-w-textarea-label {
  font-size: 11px;
  color: var(--fil-muted);
  font-family: inherit;
  display: flex;
  align-items: center;
  gap: 4px;
}
.fil-w-textarea-box {
  position: relative;
  width: 100%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  flex: 1 1 auto;
  height: 100%;
  min-height: 0;
}
.fil-w-textarea {
  box-sizing: border-box;
  width: 100%;
  min-height: 40px;
  height: 100%;
  flex: 1 1 auto;
  padding: 8px 10px;
  background: var(--fil-panel-alt);
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-field-radius);
  color: var(--fil-text);
  font-family: inherit;
  font-size: 12px;
  resize: none;
  outline: none;
  transition: border-color 0.08s;
}
.fil-w-textarea.has-toolbar {
  padding-bottom: 22px;
}
.fil-w-textarea::placeholder {
  color: color-mix(in srgb, var(--fil-text) 30%, transparent);
  font-style: italic;
}
.fil-w-textarea:focus {
  border-color: var(--fil-accent);
}
.fil-w-textarea:focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: 1px;
}
.fil-w-textarea:disabled {
  opacity: 0.5;
}
.fil-w-textarea.is-linked {
  border-color: var(--fil-accent);
  background: color-mix(in srgb, var(--fil-accent) 14%, var(--fil-panel-alt));
  color: var(--fil-muted);
  cursor: text;
}
.fil-w-floating-toolbar {
  position: absolute;
  bottom: 11px;
  left: 4px;
  right: 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  pointer-events: none;
  opacity: 0;
  transform: translateY(2px);
  transition: opacity 0.15s ease, transform 0.15s ease;
  background: color-mix(in srgb, var(--fil-panel-alt, #0d121c) 88%, transparent);
  backdrop-filter: blur(6px);
  border: 1px solid color-mix(in srgb, var(--fil-border, rgba(255,255,255,0.15)) 45%, transparent);
  border-radius: 4px;
  padding: 1px 3px;
  z-index: 2;
  height: 20px;
  box-sizing: border-box;
}
.fil-w-textarea-box:hover .fil-w-floating-toolbar,
.fil-w-textarea-box:focus-within .fil-w-floating-toolbar {
  opacity: 1;
  transform: translateY(0);
  pointer-events: auto;
}
.fil-w-tools-left {
  display: flex;
  align-items: center;
  gap: 1px;
}
.fil-w-tool-btn {
  width: 17px;
  height: 17px;
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 3px;
  color: var(--fil-muted);
  cursor: pointer;
  transition: all 0.12s ease;
}
.fil-w-tool-btn:hover:not(:disabled) {
  color: var(--fil-accent);
  background: color-mix(in srgb, var(--fil-accent) 16%, transparent);
  border-color: var(--fil-accent);
}
.fil-w-tool-btn.is-danger:hover:not(:disabled) {
  color: #f43f5e;
  background: rgba(244, 63, 94, 0.18);
  border-color: #f43f5e;
}
.fil-w-tool-btn:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
.fil-w-tools-right {
  font-size: 9.5px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  color: var(--fil-muted);
  opacity: 0.8;
  user-select: none;
  padding-right: 2px;
  line-height: 1;
}

/* ── Cyber Grip Resize Handle ── */
.fil-w-resize-grip {
  width: 100%;
  height: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: ns-resize;
  user-select: none;
  touch-action: none;
  position: relative;
  margin-top: 1px;
  opacity: 0.55;
  transition: opacity 0.15s ease;
}
.fil-w-resize-grip:hover,
.fil-w-resize-grip.is-dragging {
  opacity: 1;
}
.fil-w-grip-track {
  display: flex;
  align-items: center;
  gap: 3px;
  padding: 1px 6px;
  border-radius: 4px;
  transition: all 0.15s ease;
}
.fil-w-resize-grip:hover .fil-w-grip-track,
.fil-w-resize-grip.is-dragging .fil-w-grip-track {
  background: color-mix(in srgb, var(--fil-accent, #38bdf8) 12%, transparent);
}
.fil-w-grip-notch {
  width: 8px;
  height: 2px;
  border-radius: 1px;
  background: var(--fil-border, rgba(255, 255, 255, 0.22));
  transition: all 0.15s ease;
}
.fil-w-resize-grip:hover .fil-w-grip-notch {
  background: var(--fil-accent, #38bdf8);
  box-shadow: 0 0 4px var(--fil-accent, #38bdf8);
}
.fil-w-resize-grip.is-dragging .fil-w-grip-notch {
  background: var(--fil-accent, #38bdf8);
  box-shadow: 0 0 6px var(--fil-accent, #38bdf8);
}
.fil-w-resize-grip.is-dragging .fil-w-grip-notch:nth-child(2) {
  width: 14px;
}
</style>
