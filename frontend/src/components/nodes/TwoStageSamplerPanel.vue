<script setup lang="ts">
/** FiL panel for the two-stage sampler. Values mirror the node's native widgets. */
import { computed } from "vue";
import { FilNumberInput, FilSelect, FilSection, FilToggle } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { findFilWidget } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { TWO_STAGE_SOCKET_INPUTS } from "@/nodes2/nodes/two_stage_sampler";
import type { FilNodeState } from "@/nodes2/filState";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

function numberField(name: string, fallback: number) {
  return computed({
    get: () => {
      const value = Number(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback);
      return Number.isFinite(value) ? value : fallback;
    },
    set: (value: number) => { props.state.nodeState[name] = value; },
  });
}

function boolField(name: string, fallback: boolean) {
  return computed<"ON" | "OFF">({
    get: () => ((props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback) ? "ON" : "OFF"),
    set: (v: "ON" | "OFF") => { props.state.nodeState[name] = v === "ON"; },
  });
}

function stringField(name: string, fallback: string) {
  return computed({
    get: () => String(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback),
    set: (value: string) => { props.state.nodeState[name] = value; },
  });
}

function options(name: string, fallback: string[]): string[] {
  const widget = props.state.node ? findFilWidget(props.state.node, name) : undefined;
  const values = (widget as { options?: { values?: unknown } } | undefined)?.options?.values;
  return Array.isArray(values) && values.length ? values as string[] : fallback;
}

function isCollapsed(section: string, defaultValue = true): boolean {
  const value = (props.state.ui as Record<string, unknown>)[`collapsed_${section}`];
  return value === undefined ? defaultValue : Boolean(value);
}

function setCollapsed(section: string, value: boolean): void {
  (props.state.ui as Record<string, unknown>)[`collapsed_${section}`] = value;
}

const seed = numberField("seed", 0);
const handoff = numberField("handoff_percent", 16.67);
const stage1Steps = numberField("stage1_steps", 52);
const stage1Cfg = numberField("stage1_cfg", 4.0);
const stage2Steps = numberField("stage2_steps", 12);
const stage2Cfg = numberField("stage2_cfg", 1.0);
const finalWidth = numberField("final_width", 0);
const finalHeight = numberField("final_height", 0);
const zeroNegativeStage2 = boolField("zero_negative_stage2", false);
const afterGenerate = stringField("control_after_generate", "randomize");
const stage1Sampler = stringField("stage1_sampler_name", "euler");
const stage1Scheduler = stringField("stage1_scheduler", "simple");
const stage2Sampler = stringField("stage2_sampler_name", "euler");
const stage2Scheduler = stringField("stage2_scheduler", "simple");
const upscaleMethod = stringField("upscale_method", "bislerp");
const previewMethod = stringField("preview_method", "auto");
const settingsMode = stringField("settings_mode", "manual");
const autoProfile = stringField("auto_profile", "maximum_detail");

const automatic = computed(() => settingsMode.value === "auto");
const { setFieldEl, isLinked } = useWidgetSockets(props.state, TWO_STAGE_SOCKET_INPUTS);
const linkedTip = (name: string, own: string) => isLinked(name)
  ? t("fld_linked_tt", "Driven by the connected input — disconnect it to edit here.")
  : own;
const controlOptions = computed(() => options("control_after_generate", ["fixed", "increment", "decrement", "randomize"]));
const samplerOptions = (name: string) => computed(() => options(name, ["euler"]));
const schedulerOptions = (name: string) => computed(() => options(name, ["simple"]));
const stage1Samplers = samplerOptions("stage1_sampler_name");
const stage1Schedulers = schedulerOptions("stage1_scheduler");
const stage2Samplers = samplerOptions("stage2_sampler_name");
const stage2Schedulers = schedulerOptions("stage2_scheduler");
const resizeOptions = computed(() => options("upscale_method", ["nearest-exact", "bilinear", "area", "bicubic", "bislerp"]));
const previewOptions = computed(() => options("preview_method", ["auto", "latent2rgb", "taesd", "none"]));
const modeOptions = computed(() => options("settings_mode", ["manual", "auto"]));
const profileOptions = computed(() => options("auto_profile", ["fast", "balanced", "maximum_detail"]));
const profileOptionLabels = computed(() => ({
  fast: t("tss_profile_fast_budget", "Fast · 12 steps"),
  balanced: t("tss_profile_balanced_budget", "Balanced · 16 steps"),
  maximum_detail: t("tss_profile_maximum_detail_budget", "Maximum detail · 20 steps"),
}));
</script>

<template>
  <div class="fil-two-stage-root">
    <FilNumberInput :ref="(el: unknown) => setFieldEl('seed', el)"
      v-model="seed" :min="0" :max="0xFFFFFFFFFFFFFFFF" :step="1" :disabled="isLinked('seed')" inline-label
      :label="t('tss_seed', '🌱 Seed')" :title="linkedTip('seed', t('tss_seed_tt', 'Noise seed shared by both stages.'))" />
    <FilSelect v-model="afterGenerate" :options="controlOptions"
      :disabled="isLinked('seed') || isLinked('control_after_generate')" inline-label
      :label="t('tss_after_generate', '🔁 After generate')"
      :title="linkedTip('seed', t('tss_after_generate_tt', 'What ComfyUI does to the seed after generation.'))" />
    <FilSelect :ref="(el: unknown) => setFieldEl('settings_mode', el)"
      v-model="settingsMode" :options="modeOptions" :disabled="isLinked('settings_mode')" inline-label
      :label="t('tss_settings_mode', '⚙️ Settings')"
      :title="linkedTip('settings_mode', t('tss_settings_mode_tt', 'Manual uses the stage controls below. Auto applies the selected quality profile.'))" />
    <FilSelect v-if="automatic" :ref="(el: unknown) => setFieldEl('auto_profile', el)"
      v-model="autoProfile" :options="profileOptions" :disabled="isLinked('auto_profile')" inline-label
      :option-labels="profileOptionLabels"
      :label="t('tss_quality_profile', '✨ Quality profile')"
      :title="linkedTip('auto_profile', t('tss_profile_steps_tt', 'Target total executed steps. The actual count can vary slightly to fit the models’ valid sigma handoff and is shown in the run report.'))" />
    <FilNumberInput :ref="(el: unknown) => setFieldEl('final_width', el)"
      v-model="finalWidth" :min="0" :max="16384" :step="8" :disabled="isLinked('final_width')" inline-label
      :label="t('tss_final_width', '↔ Final width (px)')"
      :title="linkedTip('final_width', t('tss_final_width_tt', '0 keeps the aspect ratio from Final height. Both 0 keeps the input size, or uses the quality profile scale in Auto.'))" />
    <FilNumberInput :ref="(el: unknown) => setFieldEl('final_height', el)"
      v-model="finalHeight" :min="0" :max="16384" :step="8" :disabled="isLinked('final_height')" inline-label
      :label="t('tss_final_height', '↕ Final height (px)')"
      :title="linkedTip('final_height', t('tss_final_height_tt', '0 keeps the aspect ratio from Final width. Both 0 keeps the input size, or uses the quality profile scale in Auto.'))" />
    <FilSelect :ref="(el: unknown) => setFieldEl('upscale_method', el)"
      v-model="upscaleMethod" :options="resizeOptions" :disabled="isLinked('upscale_method')" inline-label
      :label="t('tss_resize_method', '🧩 Latent resize')"
      :title="linkedTip('upscale_method', t('tss_resize_method_tt', 'Interpolation used when resizing the latent for Stage 2.'))" />
    <FilToggle :model-value="zeroNegativeStage2" :label="t('tss_zero_negative_stage2', '⭕ Zero Stage 2 negative')"
      :disabled="isLinked('zero_negative_stage2')"
      :title="linkedTip('zero_negative_stage2', t('tss_zero_negative_stage2_tt', 'Replace the Stage 2 negative with explicit zero conditioning. Off keeps the negative as supplied.'))"
      @update:model-value="(v) => (zeroNegativeStage2 = v)" />
    <FilNumberInput :ref="(el: unknown) => setFieldEl('handoff_percent', el)"
      v-model="handoff" :min="0" :max="100" :step="0.01" :disabled="automatic || isLinked('handoff_percent')" inline-label
      :label="t('tss_handoff_percent', '🔀 Handoff position (%)')"
      :title="linkedTip('handoff_percent', t('tss_handoff_tt', 'Percent of Stage 1 schedule before handing off. Auto chooses a suitable point for the selected profile.'))" />

    <FilSection :title="t('tss_stage1', '🧱 Stage 1 · RAW')" :summary="`${stage1Steps} steps · CFG ${stage1Cfg}`"
      :model-value="isCollapsed('stage1', false)" @update:model-value="(v: boolean) => setCollapsed('stage1', v)" />
    <template v-if="!isCollapsed('stage1', false)">
      <FilNumberInput :ref="(el: unknown) => setFieldEl('stage1_steps', el)"
        v-model="stage1Steps" :min="2" :max="10000" :step="1" :disabled="automatic || isLinked('stage1_steps')" inline-label
        :label="t('tss_stage1_steps', '🪜 Steps')" :title="linkedTip('stage1_steps', '')" />
      <FilNumberInput :ref="(el: unknown) => setFieldEl('stage1_cfg', el)"
        v-model="stage1Cfg" :min="0" :max="100" :step="0.1" :disabled="automatic || isLinked('stage1_cfg')" inline-label
        :label="t('tss_stage1_cfg', '🎯 CFG')" :title="linkedTip('stage1_cfg', '')" />
      <FilSelect :ref="(el: unknown) => setFieldEl('stage1_sampler_name', el)"
        v-model="stage1Sampler" :options="stage1Samplers" :disabled="automatic || isLinked('stage1_sampler_name')" inline-label
        :label="t('tss_stage1_sampler', '🎲 Sampler')" :title="linkedTip('stage1_sampler_name', '')" />
      <FilSelect :ref="(el: unknown) => setFieldEl('stage1_scheduler', el)"
        v-model="stage1Scheduler" :options="stage1Schedulers" :disabled="automatic || isLinked('stage1_scheduler')" inline-label
        :label="t('tss_stage1_scheduler', '📈 Scheduler')" :title="linkedTip('stage1_scheduler', '')" />
    </template>

    <FilSection :title="t('tss_stage2', '✨ Stage 2 · Turbo / refine')" :summary="`${stage2Steps} steps · CFG ${stage2Cfg}`"
      :model-value="isCollapsed('stage2', false)" @update:model-value="(v: boolean) => setCollapsed('stage2', v)" />
    <template v-if="!isCollapsed('stage2', false)">
      <FilNumberInput :ref="(el: unknown) => setFieldEl('stage2_steps', el)"
        v-model="stage2Steps" :min="2" :max="10000" :step="1" :disabled="automatic || isLinked('stage2_steps')" inline-label
        :label="t('tss_stage2_steps', '🪜 Steps')" :title="linkedTip('stage2_steps', '')" />
      <FilNumberInput :ref="(el: unknown) => setFieldEl('stage2_cfg', el)"
        v-model="stage2Cfg" :min="0" :max="100" :step="0.1" :disabled="automatic || isLinked('stage2_cfg')" inline-label
        :label="t('tss_stage2_cfg', '🎯 CFG')" :title="linkedTip('stage2_cfg', '')" />
      <FilSelect :ref="(el: unknown) => setFieldEl('stage2_sampler_name', el)"
        v-model="stage2Sampler" :options="stage2Samplers" :disabled="automatic || isLinked('stage2_sampler_name')" inline-label
        :label="t('tss_stage2_sampler', '🎲 Sampler')" :title="linkedTip('stage2_sampler_name', '')" />
      <FilSelect :ref="(el: unknown) => setFieldEl('stage2_scheduler', el)"
        v-model="stage2Scheduler" :options="stage2Schedulers" :disabled="automatic || isLinked('stage2_scheduler')" inline-label
        :label="t('tss_stage2_scheduler', '📈 Scheduler')" :title="linkedTip('stage2_scheduler', '')" />
    </template>

    <FilSelect :ref="(el: unknown) => setFieldEl('preview_method', el)"
      v-model="previewMethod" :options="previewOptions" :disabled="isLinked('preview_method')" inline-label
      :label="t('tss_preview', '👁️ Live preview')"
      :title="linkedTip('preview_method', t('tss_preview_tt', 'How the live sampling preview is rendered.'))" />
  </div>
</template>

<style scoped>
.fil-two-stage-root {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: var(--fil-node-gap);
  padding: var(--fil-node-pad);
  color: var(--fil-text);
  font-family: ui-sans-serif, system-ui, sans-serif;
}
</style>
