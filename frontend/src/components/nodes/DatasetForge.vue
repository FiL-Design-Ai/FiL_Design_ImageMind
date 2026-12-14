<script setup lang="ts">
import { inputConnected } from "@/nodes2/graphAccess";
import { computed, onMounted, ref, toRaw, watch } from "vue";
import { FilButton, FilComboBox, FilNumberInput, FilSection, FilSegmented, FilSelect, FilTextArea, FilTextInput, FilToggle } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { NODE_CONTRACTS } from "@/api/contracts";
import { DATASET_SOCKET_INPUTS, datasetSettingsKey, type DatasetState } from "@/nodes2/nodes/dataset";
import type { LGraphNode } from "@/types/comfy";

const { state } = defineProps<{ state: DatasetState }>();
const { t } = useI18n();
const { setFieldEl, isLinked } = useWidgetSockets(state, DATASET_SOCKET_INPUTS);
const linkedTip = (name: string, own: string) =>
  isLinked(name) ? t("fld_linked_tt", "Driven by the connected input. Disconnect it to edit here.") : own;

function field<T extends string | number | boolean>(name: string, fallback: T) {
  return computed<T>({
    get: () => (state.nodeState[name] ?? state.initialValues[name] ?? fallback) as T,
    set: (value) => { state.nodeState[name] = value; },
  });
}

function collapsed(name: string) {
  return computed<boolean>({
    get: () => state.ui[name] !== false,
    set: (value) => { state.ui[name] = value; },
  });
}

const datasetName = field<string>("dataset_name", "my_lora");
const triggerWord = field<string>("trigger_word", "");
const classToken = field<string>("class_token", "");
const baseResolution = field<string>("base_resolution", "1024");
const layout = field<string>("layout", "kohya");
const repeats = field<number>("repeats", 10);
const cropMode = field<string>("crop_mode", "center");
const captionMode = field<string>("caption_mode", "natural");
const savedSource = field<string>("caption_source", "legacy");
const captionLanguage = field<string>("caption_language", "en");
const captionMaxWords = field<number>("caption_max_words", 60);
const manualCaptions = field<string>("captions", "");
const dontCaption = field<string>("dont_caption", "");
const captionInstruction = field<string>("caption_instruction", "");
const dryRun = field<boolean>("dry_run", false);
const writeMode = field<string>("write_mode", "append");
const bucketStep = field<number>("bucket_step", 64);
const captionExtension = field<string>("caption_extension", ".txt");
const imageFormat = field<string>("image_format", "png");
const jpgQuality = field<number>("jpg_quality", 95);
const seed = field<number>("seed", -1);
const formatCollapsed = collapsed("collapsed_format");
const tuningCollapsed = collapsed("collapsed_caption_tuning");

const resolutions = (NODE_CONTRACTS.FiLDatasetForge.inputs.required
  .find(widget => widget.name === "base_resolution")?.values ?? []).map(value => ({
  value, label: value + " px",
}));
const hasManual = computed(() => manualCaptions.value.split(/^\s*---+\s*$/m).some(part => part.trim()));
const captionSource = computed<string>({
  get: () => savedSource.value === "legacy"
    ? (hasManual.value || isLinked("captions") ? "manual" : captionMode.value === "none" ? "trigger" : "auto")
    : savedSource.value,
  set: (value) => {
    savedSource.value = value;
    if (value === "auto" && captionMode.value === "none") captionMode.value = "natural";
  },
});
const style = computed<string>({
  get: () => captionMode.value === "none" ? "natural" : captionMode.value,
  set: (value) => { captionMode.value = value; },
});

const imageConnected = ref(false);
const configConnected = ref(false);
function syncInputs() {
  const node = toRaw(state.node);
  imageConnected.value = inputConnected(node, "image");
  configConnected.value = inputConnected(node, "config");
}
watch(() => state.ui.linkVersion, syncInputs);
onMounted(syncInputs);

function sourceFolder(): string {
  const node = toRaw(state.node) as (LGraphNode & { getInputNode?(slot: number): LGraphNode | null }) | undefined;
  const slot = node?.inputs?.findIndex(input => input.name === "image") ?? -1;
  const source = slot >= 0 ? node?.getInputNode?.(slot) : undefined;
  const widget = source?.widgets?.find(input => input.name === "folder");
  return typeof widget?.value === "string" ? widget.value : "";
}

const linkedPath = computed(() => ["dataset_name", "trigger_word", "class_token", "repeats"].some(isLinked));
const socketRows = computed(() => {
  const visible = new Set(["dataset_name", ...DATASET_SOCKET_INPUTS.filter(isLinked)]);
  if (captionSource.value === "manual") visible.add("captions");
  if (captionSource.value === "auto" && !tuningCollapsed.value) {
    for (const name of ["caption_instruction", "dont_caption", "seed"]) visible.add(name);
  }
  if (!formatCollapsed.value) {
    visible.add("trigger_word");
    visible.add("class_token");
    if (layout.value === "kohya") visible.add("repeats");
  }
  return [...visible].join(" ");
});
const folderPreview = computed(() => {
  const name = datasetName.value.trim().replace(/[^A-Za-z0-9._-]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "dataset";
  if (layout.value === "flat") return `datasets/${name}/`;
  const tokens = [triggerWord.value, classToken.value]
    .map(token => token.replace(/[^A-Za-z0-9._ -]+/g, "").trim().replace(/\s{2,}/g, " "))
    .filter(Boolean).join(" ") || "concept";
  return `datasets/${name}/img/${repeats.value}_${tokens}/`;
});

const runtime = state.runtime;
const backendReady = computed(() => Boolean(runtime && runtime.backendReady !== false));
const result = computed(() => runtime?.resultKey === datasetSettingsKey(state) ? runtime?.result : undefined);
const completed = computed(() => result.value?.status === "checked" || result.value?.status === "saved" ? result.value : undefined);
const waitingForProvider = computed(() => captionSource.value === "auto" && !configConnected.value);
const waitingForManual = computed(() => captionSource.value === "manual" && !hasManual.value && !isLinked("captions"));
const canSave = computed(() => completed.value?.status === "checked" && !waitingForProvider.value && !waitingForManual.value);
const resultMessage = computed(() => {
  const summary = completed.value;
  if (!summary) return "";
  if (summary.status === "saved") {
    return t("dsf_saved_count", "Saved images: {frames} · Total in dataset: {total}")
      .replace("{frames}", String(summary.frames)).replace("{total}", String(summary.total));
  }
  if (summary.source === "auto") return t("dsf_auto_pending", "Automatic captions will be generated on Save.");
  if (summary.manual_deferred) return t("dsf_manual_pending", "Captions from the connected input will be read on Save.");
  return t("dsf_check_done", "Image sizes and destination checked. No files written.");
});
const saveLabel = computed(() => {
  if (runtime?.action === "save") return t("dsf_saving", "Saving…");
  return canSave.value && completed.value
    ? t("dsf_save_count", "Save images ({count})").replace("{count}", String(completed.value.frames))
    : t("dsf_save", "Save");
});

async function queue(action: "check" | "save") {
  await runtime?.queue(action);
}
</script>

<template>
  <div class="fil-ds-root" :data-socket-rows="socketRows">
    <div class="fil-ds-card" :class="{ 'is-ready': imageConnected }" aria-live="polite">
      <strong v-if="completed">{{ t("dsf_image_count", "Images: {count}").replace("{count}", String(completed.frames)) }}</strong>
      <strong v-else-if="imageConnected">{{ t("dsf_images_connected", "Images connected") }}</strong>
      <strong v-else>{{ t("dsf_connect_images", "Connect images") }}</strong>
      <p v-if="completed">
        <template v-if="sourceFolder()">{{ sourceFolder() }} · </template>
        {{ t("dsf_sizes", "Sizes after crop") }} · {{ completed.sizes.join(", ") }}
      </p>
      <p v-else-if="imageConnected">{{ t("dsf_check_hint", "Check shows the sizes and destination without generating captions.") }}</p>
      <p v-else>{{ t("dsf_input_hint", "Connect an IMAGE batch or Load Image (from Folder) to image.") }}</p>
    </div>

    <div class="fil-ds-group">
      <FilSegmented class="fil-ds-caption-source" v-model="captionSource" :options="['auto', 'manual', 'trigger']"
        :label="t('dsf_captions', 'Captions')"
        :option-labels="{ auto: t('dsf_auto', 'Auto'), manual: t('dsf_manual', 'Manual'), trigger: t('dsf_trigger', 'Trigger only') }" />
      <p v-if="waitingForProvider" class="fil-ds-hint">{{ t("dsf_provider_needed", "Connect Provider Loader to config for automatic captions.") }}</p>
      <p v-else-if="captionSource === 'auto'" class="fil-ds-hint">{{ t("dsf_provider_linked", "Provider Loader connected") }} · {{ captionLanguage.toUpperCase() }}</p>
      <p v-else-if="captionSource === 'trigger'" class="fil-ds-hint">{{ t("dsf_trigger_hint", "Captions use the trigger and class. Leave both blank to export images only.") }}</p>
      <template v-if="captionSource === 'manual'">
        <FilTextArea :ref="(el: unknown) => setFieldEl('captions', el)" :disabled="isLinked('captions')" v-model="manualCaptions"
          :rows="3" :title="linkedTip('captions', t('ds_captions', ''))" :label="t('dsf_manual_order', 'Captions in image order')"
          :placeholder="t('dsf_manual_placeholder', 'Separate captions with a line containing ---')" />
        <p v-if="isLinked('captions')" class="fil-ds-hint">{{ t("dsf_manual_linked", "Using captions from the connected input.") }}</p>
      </template>
    </div>

    <div class="fil-ds-settings">
      <FilTextInput :ref="(el: unknown) => setFieldEl('dataset_name', el)" :disabled="isLinked('dataset_name')" v-model="datasetName"
        :label="t('dsf_dataset_name', 'Dataset name')" :title="linkedTip('dataset_name', t('ds_name', ''))" placeholder="my_lora" />
      <FilComboBox v-model="baseResolution" :options="resolutions" :label="t('dsf_resolution', 'Resolution')"
        :title="t('ds_resolution', '')" :searchable="false" />
    </div>

    <div v-if="captionSource === 'auto'" class="fil-ds-group">
      <FilSection v-model="tuningCollapsed" :title="t('dsf_caption_settings', 'Caption settings')" />
      <template v-if="!tuningCollapsed">
        <FilSegmented v-model="style" :options="['natural', 'tags', 'hybrid']" :label="t('dsf_style', 'Style')"
          :option-labels="{ natural: t('dsp_opt_mode_natural', 'Text'), tags: t('dsp_opt_mode_tags', 'Tags'), hybrid: t('dsp_opt_mode_hybrid', 'Hybrid') }" />
        <FilSegmented v-model="captionLanguage" :options="['en', 'ru']" :option-labels="{ en: 'EN', ru: 'RU' }"
          :label="t('dsf_language', 'Language')" :title="t('ds_caption_lang', '')" />
        <FilNumberInput v-model="captionMaxWords" :min="4" :max="400" :step="5" inline-label
          :label="t('dsf_max_words', 'Max words')" :title="t('ds_caption_words', '')" />
        <FilTextArea data-fil-dataset-field="dont_caption" :ref="(el: unknown) => setFieldEl('dont_caption', el)" :disabled="isLinked('dont_caption')" v-model="dontCaption"
          :label="t('dsp_label_dont_caption', 'Never mention')" :title="linkedTip('dont_caption', t('ds_dont_caption', ''))" />
        <FilTextArea data-fil-dataset-field="caption_instruction" :ref="(el: unknown) => setFieldEl('caption_instruction', el)" :disabled="isLinked('caption_instruction')" v-model="captionInstruction"
          :label="t('dsp_label_caption_instruction', 'Extra instruction')" :title="linkedTip('caption_instruction', t('ds_caption_instruction', ''))" />
        <FilNumberInput data-fil-dataset-field="seed" :ref="(el: unknown) => setFieldEl('seed', el)" :disabled="isLinked('seed')" v-model="seed" seed-action
          :min="-1" :max="999999999999" :step="1" inline-label
          :label="t('dsp_label_seed', 'Caption seed')" :title="linkedTip('seed', t('ds_seed', ''))" />
      </template>
    </div>

    <div class="fil-ds-group">
      <FilSection v-model="formatCollapsed" :title="t('dsf_format_settings', 'Format, crop and advanced')" :summary="layout === 'kohya' ? 'Kohya' : 'Flat'" />
      <template v-if="!formatCollapsed">
        <FilSegmented v-model="writeMode" :options="['append', 'overwrite']" :label="t('dsf_write_mode', 'Save mode')"
          :option-labels="{ append: t('dsf_append', 'Append'), overwrite: t('dsf_overwrite', 'Overwrite') }" :title="t('ds_write_mode', '')" />
        <FilTextInput data-fil-dataset-field="trigger_word" :ref="(el: unknown) => setFieldEl('trigger_word', el)" :disabled="isLinked('trigger_word')" v-model="triggerWord"
          :label="t('dsf_trigger_word', 'Trigger word')" :title="linkedTip('trigger_word', t('ds_trigger', ''))" />
        <FilTextInput data-fil-dataset-field="class_token" :ref="(el: unknown) => setFieldEl('class_token', el)" :disabled="isLinked('class_token')" v-model="classToken"
          :label="t('dsf_class', 'Class')" :title="linkedTip('class_token', t('ds_class', ''))" />
        <FilSegmented v-model="layout" :options="['kohya', 'flat']" :option-labels="{ kohya: 'Kohya', flat: 'Flat' }"
          :label="t('dsf_layout', 'Layout')" :title="t('ds_layout', '')" />
        <FilNumberInput v-if="layout === 'kohya'" data-fil-dataset-field="repeats" :ref="(el: unknown) => setFieldEl('repeats', el)" :disabled="isLinked('repeats')" v-model="repeats"
          :min="1" :max="1000" :step="1" inline-label :label="t('dsp_label_repeats', 'Repeats')" :title="linkedTip('repeats', t('ds_repeats', ''))" />
        <FilSegmented v-model="cropMode" :options="['center', 'entropy']"
          :option-labels="{ center: t('dsf_center', 'Center'), entropy: t('dsf_detail', 'Detail') }"
          :label="t('dsf_crop', 'Crop')" :title="t('ds_crop_mode', '')" />
        <FilNumberInput v-model="bucketStep" :min="8" :max="256" :step="8" inline-label
          :label="t('dsp_label_bucket_step', 'Bucket step')" :title="t('ds_bucket_step', '')" />
        <FilSelect v-model="captionExtension" :options="['.txt', '.caption']" inline-label
          :label="t('dsp_label_caption_ext', 'Caption ext.')" :title="t('ds_caption_ext', '')" />
        <FilSegmented v-model="imageFormat" :options="['png', 'jpg']" :option-labels="{ png: 'PNG', jpg: 'JPG' }"
          :label="t('dsp_label_image_format', 'File format')" :title="t('ds_image_format', '')" />
        <FilNumberInput v-if="imageFormat === 'jpg'" v-model="jpgQuality" :min="50" :max="100" :step="1" inline-label
          :label="t('dsp_label_jpg_quality', 'JPG quality')" :title="t('ds_jpg_quality', '')" />
        <FilToggle :model-value="dryRun ? 'ON' : 'OFF'" @update:model-value="(value) => dryRun = value === 'ON'"
          :label="t('dsf_run_check', 'Check only on ComfyUI Run')" :title="t('ds_dry_run', '')" />
      </template>
    </div>

    <div v-if="completed && !runtime?.issue" class="fil-ds-card fil-ds-result is-ready" aria-live="polite">
      <strong>{{ completed.status === 'saved' ? t('dsf_saved', 'Dataset saved')
        : canSave ? t('dsf_ready', 'Ready to save') : t('dsf_checked', 'Check complete') }}</strong>
      <p>{{ resultMessage }}</p>
      <code class="fil-ds-path" :title="completed.path"><template v-for="(part, index) in completed.path.split('/')" :key="index">{{ index ? '/' : '' }}<wbr v-if="index">{{ part }}</template></code>
      <p v-if="completed.status === 'checked' && completed.removed" class="fil-ds-warning">
        {{ t("dsf_replacing", "Existing image and caption files to replace: {count}").replace("{count}", String(completed.removed)) }}
      </p>
      <p v-if="completed.upscaled" class="fil-ds-warning">
        {{ t("dsf_upscaled", "Images enlarged to fit their bucket: {count}").replace("{count}", String(completed.upscaled)) }}
      </p>
      <p v-if="completed.source === 'manual' && completed.manual_count > 1 && completed.manual_count !== completed.frames" class="fil-ds-warning">
        {{ t("dsf_caption_count", "Captions: {captions} for {frames} images. Captions are matched by order.")
          .replace("{captions}", String(completed.manual_count)).replace("{frames}", String(completed.frames)) }}
      </p>
      <p v-if="completed.missing_captions" class="fil-ds-warning">
        {{ t("dsf_missing_captions", "Images without a description: {count}").replace("{count}", String(completed.missing_captions)) }}
      </p>
    </div>
    <div v-else-if="result?.status === 'error' || runtime?.issue" class="fil-ds-card fil-ds-error" role="status">
      {{ result?.status === "error" ? result.message : runtime?.issue === "queue"
        ? t("dsf_queue_error", "Could not queue Dataset Forge. Check the ComfyUI queue and try again.")
        : runtime?.issue === "cancelled" ? t("dsf_cancelled", "Run cancelled.")
        : runtime?.issue === "inputs" ? t("dsf_inputs_changed", "Inputs changed. Check again before saving.")
        : runtime?.issue === "linked_mode" ? t("dsf_linked_mode", "Disconnect the dry_run link to use these buttons.")
        : t("dsf_execution_error", "Dataset Forge stopped. See the ComfyUI execution error for details.") }}
    </div>
    <p v-else-if="imageConnected && !linkedPath" class="fil-ds-hint">
      <code class="fil-ds-path" :title="folderPreview">{{ folderPreview }}</code>
    </p>

    <p v-if="runtime?.backendReady === false" class="fil-ds-card fil-ds-error" role="status">
      {{ t("dsf_restart", "Restart ComfyUI and refresh this tab to activate the updated Dataset Forge.") }}
    </p>
    <div class="fil-ds-actions">
      <FilButton :label="runtime?.action === 'check' ? t('dsf_checking', 'Checking…') : t('dsf_check', 'Check')"
        :disabled="!backendReady || !imageConnected || Boolean(runtime?.action)" :title="t('ds_dry_run', '')" @click="queue('check')" />
      <FilButton :label="saveLabel"
        variant="accent" :disabled="!backendReady || !canSave || Boolean(runtime?.action)" @click="queue('save')" />
    </div>
  </div>
</template>

<style scoped>
.fil-ds-root {
  display: grid;
  gap: 10px;
  padding: var(--fil-node-pad);
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  color: var(--fil-text);
  font: 12px/1.45 ui-sans-serif, system-ui, sans-serif;
}
.fil-ds-card {
  display: grid;
  gap: 2px;
  min-width: 0;
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-radius, 6px);
  background: var(--fil-panel-alt);
  padding: 8px 10px;
}
.fil-ds-card strong { color: var(--fil-accent-text); font-size: 12px; }
.fil-ds-card.is-ready strong { color: var(--fil-ok); }
.fil-ds-card p, .fil-ds-hint { margin: 0; color: var(--fil-muted); font-size: 11px; }
.fil-ds-card .fil-ds-warning { color: var(--fil-warn, #eab96d); }
.fil-ds-card.fil-ds-error { color: var(--fil-danger); }
.fil-ds-group { display: grid; gap: var(--fil-node-gap); min-width: 0; }
.fil-ds-root .fil-ds-caption-source { grid-template-columns: minmax(0, 1fr); gap: 4px; }
.fil-ds-caption-source:deep(.fil-w-pill) { grid-column: 1; width: 100%; }
.fil-ds-caption-source:deep(.fil-w-segmented-label) { color: var(--fil-text); font-weight: 600; }
.fil-ds-settings, .fil-ds-actions { display: grid; grid-template-columns: 1.4fr 1fr; gap: 8px; min-width: 0; }
.fil-ds-actions { grid-template-columns: 1fr 1.15fr; }
.fil-ds-settings :deep(.fil-w-text), .fil-ds-settings :deep(.fil-combo) {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 3px;
  min-width: 0;
}
.fil-ds-settings :deep(.fil-w-text-input), .fil-ds-settings :deep(.fil-combo-trigger) { grid-column: 1; }
.fil-ds-path { color: var(--fil-text); overflow-wrap: anywhere; user-select: text; }
</style>

<style>
/* Nodes 2.0 draws widget sockets in its own rows. Keep wired rows and rows for
   open fields available, with only the socket and label above the FiL panel. */
.lg-node:has(.fil-ds-root) {
  /* The host's minimum still includes the space for the native textareas. */
  min-height: 0;
}
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="trigger_word"])) [data-widget-name="trigger_word"],
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="class_token"])) [data-widget-name="class_token"],
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="repeats"])) [data-widget-name="repeats"],
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="captions"])) [data-widget-name="captions"],
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="seed"])) [data-widget-name="seed"],
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="dont_caption"])) [data-widget-name="dont_caption"],
.lg-node:has(.fil-ds-root):not(:has(.fil-ds-root[data-socket-rows~="caption_instruction"])) [data-widget-name="caption_instruction"] {
  display: none;
}
.lg-node:has(.fil-ds-root) .lg-node-widget [node-type="FiLDatasetForge"]:has(textarea[hideonzoom]) > div {
  background: transparent;
}
.lg-node:has(.fil-ds-root) .lg-node-widget [node-type="FiLDatasetForge"]:has(textarea[hideonzoom]) :is(textarea, [role="group"]) {
  display: none;
}
</style>
