<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { imageUrl } from "@/api/client";
import FilButton from "@/components/widgets/FilButton.vue";
import FilIcon from "@/components/widgets/FilIcon.vue";
import FilToggle from "@/components/widgets/FilToggle.vue";
import { useI18n } from "@/composables/useI18n";
import type { PauseState } from "@/nodes2/nodes/pause";

const { state } = defineProps<{ state: PauseState }>();
const { t } = useI18n();
const pauseOnRun = computed<"ON" | "OFF">({
  get: () => state.nodeState.mode === "pass" ? "OFF" : "ON",
  set: (value) => { state.nodeState.mode = value === "ON" ? "pause" : "pass"; },
});
const preview = computed(() => state.runtime.preview);
const images = computed(() => preview.value?.images ?? []);
const index = ref(0);
const frame = computed(() => images.value[index.value]);
const url = computed(() => frame.value ? imageUrl(frame.value) : "");
const busy = ref(false);
const feedback = ref("");
// Temporary file/clipboard messages must not permanently hide the gate state.
watch(feedback, (message, _, onCleanup) => {
  if (!message) return;
  const timer = window.setTimeout(() => { feedback.value = ""; }, 2500);
  onCleanup(() => window.clearTimeout(timer));
});
const failed = ref(false);
const hasFrame = computed(() => Boolean(url.value) && !failed.value);
const canContinue = computed(() => pauseOnRun.value === "ON" && Boolean(preview.value?.token));
const status = computed(() => {
  if (pauseOnRun.value === "OFF") return t("pause_status_pass", "Pass · runs through");
  if (preview.value?.status === "continued") return t("pause_status_continued", "Continued");
  if (preview.value?.token) return t("pause_status_paused", "Paused · ready to continue");
  return t("pause_status_ready", "Press Run to pause here");
});
watch(images, (next, previous) => {
  if (next[0]?.filename !== previous[0]?.filename) index.value = 0;
  feedback.value = "";
});
watch(url, () => { failed.value = false; });

async function queue(action: string) {
  busy.value = true;
  feedback.value = "";
  try {
    await state.runtime.queue(action);
  } catch {
    feedback.value = t("pause_queue_failed", "Could not queue this action.");
  } finally {
    busy.value = false;
  }
}

async function imageBlob(src: string): Promise<Blob> {
  const response = await fetch(src);
  if (!response.ok) throw new Error("Preview unavailable");
  return response.blob();
}

async function saveDisk() {
  try {
    const blob = await imageBlob(url.value);
    const localUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = localUrl;
    link.download = "Pause.png";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(localUrl), 1000);
  } catch {
    feedback.value = t("pause_download_failed", "Could not download image.");
  }
}

async function copy() {
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": imageBlob(url.value) })]);
    feedback.value = t("pause_copied", "Image copied");
  } catch {
    feedback.value = t("pause_copy_failed", "Could not copy image.");
  }
}

async function saveOutput() {
  if (!frame.value) return;
  const src = new URL(url.value, location.href);
  const filename = frame.value.filename.replace(/^ComfyUI_temp_/, "Pause_");
  try {
    const data = new FormData();
    data.append("image", await imageBlob(src.href), filename);
    data.append("type", "output");
    const response = await fetch(new URL("upload/image", src), { method: "POST", body: data });
    if (!response.ok) throw new Error("Save failed");
    const saved = await response.json() as { name: string };
    feedback.value = `output/${saved.name}`;
  } catch {
    feedback.value = t("pause_save_failed", "Could not save to output.");
  }
}
</script>

<template>
  <section class="fil-pause">
    <div class="fil-pause-viewer">
      <div class="fil-pause-frame">
        <img v-if="hasFrame" :src="url" :alt="t('pause_preview', 'Paused image')" @error="failed = true">
        <span v-else-if="failed">{{ t("pause_preview_expired", "Preview expired. Run again.") }}</span>
        <div v-else-if="preview?.latent_shape.length" class="fil-pause-placeholder">
          <strong>LATENT</strong>
          <code>{{ preview.latent_shape.join(" × ") }}</code>
          <span>{{ t("pause_latent_preview", "Connect an IMAGE for preview.") }}</span>
        </div>
        <div v-else class="fil-pause-placeholder">
          <FilIcon name="camera" :size="19" aria-hidden="true" />
          <span>{{ t("pause_empty", "IMAGE preview") }}</span>
        </div>
      </div>
      <div class="fil-pause-rail" role="group" :aria-label="t('pause_tools', 'Image actions')">
        <a class="fil-pause-open" :href="hasFrame ? url : undefined" :aria-disabled="!hasFrame"
          :aria-label="t('pause_open', 'Open')" :title="t('pause_open', 'Open')" target="_blank" rel="noopener">
          <FilIcon name="expand" :size="14" aria-hidden="true" />
        </a>
        <FilButton variant="icon" icon="copy" :disabled="!hasFrame"
          :aria-label="t('pause_copy', 'Copy')" :title="t('pause_copy', 'Copy')" @click="copy" />
        <FilButton variant="icon" icon="download" :disabled="!hasFrame"
          :aria-label="t('pause_download', 'Download PNG')" :title="t('pause_download', 'Download PNG')" @click="saveDisk" />
        <FilButton variant="icon" icon="saveToFolder" :disabled="!hasFrame"
          :aria-label="t('pause_output', 'Save to ComfyUI/output')" :title="t('pause_output', 'Save to ComfyUI/output')" @click="saveOutput" />
      </div>
      <div class="fil-pause-caption">
        <div class="fil-pause-status" role="status" :title="feedback || status">
          <i class="fil-pause-indicator" :class="{ active: canContinue && preview?.status === 'paused' }" aria-hidden="true" />
          <span>{{ feedback || status }}</span>
        </div>
        <div v-if="images.length > 1" class="fil-pause-batch">
          <FilButton class="fil-pause-prev" variant="icon" icon="chevronRight"
            :aria-label="t('pause_previous', 'Previous image')" :title="t('pause_previous', 'Previous image')"
            @click="index = (index + images.length - 1) % images.length" />
          <span>{{ index + 1 }} / {{ images.length }}</span>
          <FilButton variant="icon" icon="chevronRight"
            :aria-label="t('pause_next', 'Next image')" :title="t('pause_next', 'Next image')"
            @click="index = (index + 1) % images.length" />
        </div>
      </div>
    </div>
    <div class="fil-pause-controls">
      <FilToggle v-model="pauseOnRun" bare :label="t('pause_on_run', 'Pause on Run')" />
      <FilButton class="fil-pause-regenerate" variant="icon" icon="repeat" :disabled="busy"
        :aria-label="t('pause_regenerate', 'Regenerate')" :title="t('pause_regenerate', 'Regenerate')"
        @click="queue('regenerate')" />
      <FilButton class="fil-pause-continue" variant="accent" icon="play"
        :label="t('pause_continue', 'Continue')" :disabled="busy || !canContinue"
        @click="preview?.token && queue(preview.token)" />
    </div>
  </section>
</template>

<style scoped>
.fil-pause {
  box-sizing: border-box;
  display: grid;
  grid-template-rows: minmax(120px, 1fr) auto;
  gap: 8px;
  width: 100%;
  height: 100%;
  padding: 6px 8px 8px;
  color: var(--fil-text);
  font: 11px/1.35 system-ui, sans-serif;
}
.fil-pause-viewer {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 34px;
  grid-template-rows: minmax(0, 1fr) auto;
  overflow: hidden;
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-radius, 5px);
}
.fil-pause-frame {
  position: relative;
  display: grid;
  place-items: center;
  overflow: hidden;
  background: var(--fil-input-bg, #171b23);
  color: var(--fil-muted);
  text-align: center;
}
.fil-pause-frame img {
  position: absolute;
  inset: 5px;
  width: calc(100% - 10px);
  height: calc(100% - 10px);
  object-fit: contain;
}
.fil-pause-placeholder {
  display: grid;
  justify-items: center;
  gap: 5px;
  padding: 8px;
}
.fil-pause-placeholder :is(strong, code) { color: var(--fil-text); }
.fil-pause-rail {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 1px;
  border-inline-start: 1px solid var(--fil-border);
  background: var(--fil-surface-1);
}
.fil-pause-rail :deep(.fil-w-btn-icon), .fil-pause-batch :deep(.fil-w-btn-icon), .fil-pause-open {
  border-color: transparent;
  background: transparent;
  color: var(--fil-muted);
}
.fil-pause-open {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 4px;
}
.fil-pause-open[aria-disabled="true"] { opacity: .4; }
.fil-pause-open[href]:hover, .fil-pause-rail :deep(.fil-w-btn-icon:hover:not(:disabled)),
.fil-pause-batch :deep(.fil-w-btn-icon:hover:not(:disabled)) {
  background: var(--fil-surface-3);
  border-color: transparent;
  color: var(--fil-text);
}
.fil-pause-open:focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: -2px;
}
.fil-pause-caption {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-width: 0;
  min-height: 28px;
  gap: 8px;
  padding: 0 4px 0 9px;
  border-top: 1px solid var(--fil-border);
  background: var(--fil-surface-1);
  color: var(--fil-muted);
}
.fil-pause-status, .fil-pause-batch {
  display: flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.fil-pause-status { min-width: 0; }
.fil-pause-status span { overflow: hidden; text-overflow: ellipsis; }
.fil-pause-indicator {
  flex: 0 0 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}
.fil-pause-indicator.active { background: var(--fil-accent); }
.fil-pause-batch { font-variant-numeric: tabular-nums; }
.fil-pause-prev :deep(svg) { transform: rotate(180deg); }
.fil-pause-controls {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(86px, .7fr);
  align-items: center;
  gap: 6px;
}
.fil-pause-regenerate {
  width: var(--fil-control-h);
  height: var(--fil-control-h);
}
</style>
