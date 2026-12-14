<script setup lang="ts">
/**
 * FiLKSampler — sampler settings (mirrors nodes/node_ksampler.py).
 *
 * The Jelly slider has a smaller travel range for Steps and CFG. Exact
 * editing and workflow restore still use the full ranges from the schema.
 *
 * The Seed mode picker binds to ComfyUI's own control_after_generate widget.
 */
import { graphLink, inputLinkId } from "@/nodes2/graphAccess";
import { computed, onMounted, ref, toRaw, watchEffect } from "vue";
import { FilNumberInput, FilSelect, FilComboBox, FilToggle, FilSection } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { findFilWidget } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { KSAMPLER_EXTERNAL_SOCKETS, KSAMPLER_SOCKET_INPUTS } from "@/nodes2/nodes/ksampler";
import { readLinkedInputs } from "@/nodes2/widgetInputSockets";
import { providerApi, type SamplerOptionsPayload } from "@/api/client";
import type { FilNodeState } from "@/nodes2/filState";
import type { LGraphNode } from "@/types/comfy";
import KSamplerJelly from "@/ui/ksampler/KSamplerJelly.vue";
import type { IconName } from "@/composables/icons";

const props = defineProps<{ state: FilNodeState }>();
const { t, state: locale } = useI18n();

function panelLabel(label: string): string {
  return label.replace(/^[^\p{L}\p{N}]+/u, "");
}

/** Which installed samplers read eta / bongmath — served by the backend
 * (`GET /fil_design_imagemind/sampler_options`), which is the only place that
 * knows the real installed set (RES4LYF and friends register at runtime).
 * Module-level promise so ten KSampler nodes on a graph fetch once. */
let samplerOptionsPromise: Promise<SamplerOptionsPayload> | null = null;
function loadSamplerOptions(): Promise<SamplerOptionsPayload> {
  samplerOptionsPromise ??= providerApi.samplerOptions()
    .catch((err) => { samplerOptionsPromise = null; throw err; });
  return samplerOptionsPromise;
}

const etaSamplers = ref<Set<string> | null>(null);
const bongmathSamplers = ref<Set<string> | null>(null);
onMounted(() => {
  loadSamplerOptions()
    .then((p) => {
      etaSamplers.value = new Set(p.eta ?? []);
      bongmathSamplers.value = new Set(p.bongmath ?? []);
    })
    // Fail-open: without the server's verdict every widget stays enabled —
    // a widget wrongly grayed out is worse than one that does nothing.
    .catch(() => {});
});

const { setFieldEl, isLinked } = useWidgetSockets(props.state, KSAMPLER_SOCKET_INPUTS);
const externalNames = [...KSAMPLER_EXTERNAL_SOCKETS.map(([name]) => name), "script"];
const externalLinks = computed(() => {
  void props.state.ui.linkVersion;
  const node = toRaw(props.state.node);
  return node ? readLinkedInputs(node, externalNames) : {};
});

function scriptMayUseHighResSettings(node: LGraphNode): boolean {
  const visited = new Set<LGraphNode>();
  let current = node;
  let index = current.inputs?.findIndex((slot) => slot.name === "script") ?? -1;
  while (!visited.has(current)) {
    visited.add(current);
    const slot = current.inputs?.[index];
    const linkId = inputLinkId(current, index);
    if (linkId == null) {
      // An unresolved wireless or third-party source may supply HighRes Fix.
      return slot?.name ? Boolean(readLinkedInputs(current, [slot.name])[slot.name]) : false;
    }
    const graph = current.graph;
    const native = current as LGraphNode & { getInputNode?: (index: number) => LGraphNode | null };
    const originId = graphLink(graph, linkId)?.origin_id;
    const upstream = graph && (native.getInputNode?.(index)
      ?? (originId == null ? undefined : graph.getNodeById?.(originId)));
    if (!upstream) return true;
    const type = upstream.comfyClass ?? upstream.type;
    if (type === "FiLHighResFix" && !readLinkedInputs(upstream, ["upscale_type"]).upscale_type) {
      return findFilWidget(upstream, "upscale_type")?.value !== "pixel";
    }
    if (type !== "FiLNoiseControl" && type !== "Reroute") return true;
    current = upstream;
    index = type === "Reroute" ? 0 : (current.inputs?.findIndex((input) => input.name === "script") ?? -1);
  }
  return true;
}

const usesHighResSettings = ref(false);
watchEffect((onCleanup) => {
  const node = toRaw(props.state.node);
  if (!node || !externalLinks.value.script) {
    usesHighResSettings.value = false;
    return;
  }
  const syncScript = () => { usesHighResSettings.value = scriptMayUseHighResSettings(node); };
  syncScript();
  // An upstream wire can change without a connections event on this node.
  const timer = setInterval(syncScript, 250);
  onCleanup(() => clearInterval(timer));
});

const overrides = computed<Record<string, string>>(() => {
  const links = externalLinks.value;
  const fields: Record<string, string> = {};
  if (links.noise) fields.seed = "NOISE";
  if (links.sigmas) {
    fields.steps = fields.denoise = "SIGMAS";
    if (!usesHighResSettings.value) fields.scheduler = "SIGMAS";
  }
  if (!usesHighResSettings.value) {
    if (links.guider) fields.cfg = "GUIDER";
    if (links.sampler) fields.sampler_name = fields.eta = fields.bongmath = "SAMPLER";
  }
  return fields;
});
const isUnavailable = (name: string) => Boolean(overrides.value[name]) || isLinked(name);
const linkedTip = (name: string, own: string) =>
  overrides.value[name]
    ? t("ksp_external_input_tt", "Driven by the connected {input} input.").replace("{input}", overrides.value[name])
    : isLinked(name) ? t("fld_linked_tt", "Driven by the connected input - disconnect it to edit here.") : own;

function numberField(name: string, fallback: number) {
  return computed({
    get: () => {
      const raw = Number(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback);
      return Number.isFinite(raw) ? raw : fallback;
    },
    set: (v: number) => { props.state.nodeState[name] = v; },
  });
}
function stringField(name: string, fallback: string) {
  return computed({
    get: () => String(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback),
    set: (v: string) => { props.state.nodeState[name] = v; },
  });
}
function boolField(name: string, fallback: boolean) {
  return computed<"ON" | "OFF">({
    get: () => ((props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback) ? "ON" : "OFF"),
    set: (v: "ON" | "OFF") => { props.state.nodeState[name] = v === "ON"; },
  });
}

/**
 * Sampler and scheduler lists come from the running ComfyUI, never from a
 * literal here: they grow with every sampler pack the user installs, and a
 * hardcoded list would quietly hide the ones this panel had not heard of.
 */
function comboOptions(name: string, fallback: string[]): string[] {
  const node = props.state.node;
  const w = node ? findFilWidget(node, name) : null;
  const vals = (w as { options?: { values?: unknown } } | null)?.options?.values;
  return Array.isArray(vals) && vals.length ? (vals as string[]) : fallback;
}

function isCollapsed(section: string): boolean {
  const stored = (props.state.ui as Record<string, unknown>)[`collapsed_${section}`];
  return stored === undefined ? true : Boolean(stored);
}
function setCollapsed(section: string, collapsed: boolean) {
  (props.state.ui as Record<string, unknown>)[`collapsed_${section}`] = collapsed;
}

// While the rows are clipped, the ports stay at the Advanced header.
function parkAdvanced(el: Element) {
  el.setAttribute("inert", "");
}
function showAdvanced(el: Element) {
  el.removeAttribute("inert");
}

const seed = numberField("seed", 0);
const controlAfterGenerate = stringField("control_after_generate", "randomize");
const steps = numberField("steps", 20);
const cfg = numberField("cfg", 7.0);
const samplerName = stringField("sampler_name", "euler");
const scheduler = stringField("scheduler", "normal");
const denoise = numberField("denoise", 1.0);
const eta = numberField("eta", 1.0);
const bongmath = boolField("bongmath", true);
const previewMethod = stringField("preview_method", "auto");
const vaeDecode = stringField("vae_decode", "true");
const addNoise = boolField("add_noise", true);
const startAtStep = numberField("start_at_step", 0);
const endAtStep = numberField("end_at_step", -1);
const keepLeftoverNoise = boolField("keep_leftover_noise", true);

/** The selected sampler ignores the widget's value entirely (the backend
 * drops it before sampling). null = server verdict not in yet → stay enabled. */
const etaIgnored = computed(
  () => !isLinked("sampler_name") && etaSamplers.value !== null && !etaSamplers.value.has(samplerName.value),
);
const bongmathIgnored = computed(
  () => !isLinked("sampler_name") && bongmathSamplers.value !== null && !bongmathSamplers.value.has(samplerName.value),
);

const controlOptions = computed(() => comboOptions("control_after_generate", ["fixed", "increment", "decrement", "randomize"]));
const seedModes: Record<string, { label: string; icon: IconName }> = {
  fixed: { label: "Fixed Value", icon: "pencil" },
  increment: { label: "Increment", icon: "arrowUp" },
  decrement: { label: "Decrement", icon: "arrowDown" },
  "increment-wrap": { label: "Increment (wrap)", icon: "repeat" },
  randomize: { label: "Randomize", icon: "sparkle" },
};
const seedModeOptions = computed(() => controlOptions.value.map((value) => ({ value, ...seedModes[value] })));
const samplerOptions = computed(() => comboOptions("sampler_name", ["euler"]).map((value) => ({ value })));
const schedulerOptions = computed(() => comboOptions("scheduler", ["normal"]).map((value) => ({ value })));
const previewOptions = computed(() => comboOptions("preview_method", ["auto", "latent2rgb", "taesd", "vae_decoded_only", "none"]));
const vaeDecodeOptions = computed(() => comboOptions("vae_decode", ["true", "true (tiled)", "false"]));
</script>

<template>
  <div class="fil-ks-root is-modern" :data-steps="steps" :lang="locale.lang">
    <div :ref="(el: unknown) => setFieldEl('seed', el)" class="fil-ks-seed">
      <span class="fil-ks-caption">{{ panelLabel(t('ksp_seed', 'Seed')) }}</span>
      <div class="fil-ks-seed-field">
        <FilNumberInput v-model="seed" seed-action :seed-mode-linked="isLinked('control_after_generate')" @new-fixed="controlAfterGenerate = 'fixed'" :min="0" :max="Number.MAX_SAFE_INTEGER" :step="1" safe-integer
          :aria-label="panelLabel(t('ksp_seed', 'Seed'))" :disabled="isUnavailable('seed')"
          :title="linkedTip('seed', t('ks_seed', 'Noise seed.'))" />
        <FilComboBox v-model="controlAfterGenerate" class="fil-ks-seed-mode"
          :data-seed-mode="controlAfterGenerate"
          :options="seedModeOptions" :disabled="isUnavailable('seed')"
          :title="linkedTip('seed', t('ksp_after_generate_tt', 'What ComfyUI does to the seed once the prompt has run.'))" />
      </div>
    </div>
    <!-- Stock ComfyUI grays the after-generate combo out while seed is linked:
         the seed no longer belongs to the widget, so neither does its cycle
         control. -->

    <KSamplerJelly :ref="(el: unknown) => setFieldEl('steps', el)"
      v-model="steps" :min="1" :max="100" :exact-max="10000" :step="1" :precision="0"
      :disabled="isUnavailable('steps')" :label="panelLabel(t('ksp_steps', 'Steps'))"
      :title="linkedTip('steps', t('ks_steps', 'Number of denoising steps.'))" />
    <KSamplerJelly :ref="(el: unknown) => setFieldEl('cfg', el)"
      v-model="cfg" :min="0" :max="10" :exact-max="100" :step="0.1" :precision="1"
      :disabled="isUnavailable('cfg')" :label="panelLabel(t('ksp_cfg', 'CFG'))"
      :title="linkedTip('cfg', t('ks_cfg', 'Classifier-free guidance scale.'))" />

    <FilComboBox :ref="(el: unknown) => setFieldEl('sampler_name', el)"
      v-model="samplerName" class="fil-ks-choice" :options="samplerOptions" compact
      :searchable="false" :disabled="isUnavailable('sampler_name')"
      :label="panelLabel(t('ksp_sampler', '🎲 Sampler'))"
      :title="linkedTip('sampler_name', t('ks_sampler', 'Sampling algorithm.'))" />
    <FilComboBox :ref="(el: unknown) => setFieldEl('scheduler', el)"
      v-model="scheduler" class="fil-ks-choice" :options="schedulerOptions" compact
      :searchable="false" :disabled="isUnavailable('scheduler')"
      :label="panelLabel(t('ksp_scheduler', '📈 Scheduler'))"
      :title="linkedTip('scheduler', t('ks_scheduler', 'Noise schedule.'))" />
    <KSamplerJelly :ref="(el: unknown) => setFieldEl('denoise', el)"
      v-model="denoise" :min="0" :max="1" :exact-max="1" :step="0.01" :precision="2"
      :disabled="isUnavailable('denoise')" :label="panelLabel(t('ksp_denoise', 'Denoise'))"
      :title="linkedTip('denoise', t('ks_denoise', 'Denoise strength (1.0 = full).'))" />

    <FilSection class="fil-ks-advanced-header" :title="panelLabel(t('ksp_section_advanced', '⚙️ Advanced'))"
      :model-value="isCollapsed('advanced')" @update:model-value="(v: boolean) => setCollapsed('advanced', v)" />
    <Transition name="fil-ks-fold"
      @before-enter="parkAdvanced" @after-enter="showAdvanced" @before-leave="parkAdvanced">
      <div v-if="!isCollapsed('advanced')" class="fil-ks-advanced">
        <div class="fil-ks-advanced-fields">
          <FilNumberInput :ref="(el: unknown) => setFieldEl('eta', el)"
            v-model="eta" :min="0" :max="100" :step="0.01" :disabled="isUnavailable('eta') || etaIgnored"
            :label="t('ksp_eta', '🌀 Eta')" inline-label
            :title="linkedTip('eta', etaIgnored
              ? t('ksp_eta_ignored_tt', 'This sampler ignores eta — only ancestral/SDE samplers use it.')
              : t('ks_eta', 'Noise multiplier for ancestral/SDE samplers (1.0 = standard, 0.0 = deterministic).'))" />
          <FilToggle :model-value="bongmath" :label="t('ksp_bongmath', '🧮 Bongmath')"
            :disabled="isUnavailable('bongmath') || bongmathIgnored"
            :title="linkedTip('bongmath', bongmathIgnored
              ? (samplerName === 'linear/euler'
                ? t('ksp_linear_bongmath_tt', 'Single-stage linear/euler has no implicit stage for Bongmath to correct.')
                : t('ksp_bongmath_ignored_tt', 'This sampler does not read the bongmath toggle.'))
              : t('ks_bongmath', 'Enable the correction on samplers that implement Bongmath.'))"
            @update:model-value="(v) => (bongmath = v)" />
          <FilSelect v-model="previewMethod" :options="previewOptions" inline-label
            :label="t('ksp_preview', '👁️ Preview')" :title="t('ks_preview', 'How the live sampling preview is rendered.')" />
          <FilSelect v-model="vaeDecode" :options="vaeDecodeOptions" inline-label
            :label="t('ksp_vae_decode', '🖼️ VAE decode')" :title="t('ks_vae_decode', 'Decode the result to an IMAGE preview/output. Needs a VAE.')" />
          <FilToggle :ref="(el: unknown) => setFieldEl('add_noise', el)"
            v-model="addNoise" :disabled="isLinked('add_noise')"
            :label="t('ksp_add_noise', 'Add noise')"
            :title="linkedTip('add_noise', t('ks_add_noise', 'Add initial noise before the selected step range, including noise from a connected NOISE input. A connected NOISE still supplies the seed.'))" />
          <FilNumberInput :ref="(el: unknown) => setFieldEl('start_at_step', el)"
            v-model="startAtStep" :min="0" :max="10000" :step="1" :disabled="isLinked('start_at_step')"
            :label="t('ksp_start_at_step', 'Start step')" inline-label
            :title="linkedTip('start_at_step', t('ks_start_at_step', 'First transition in the active sigma schedule, starting at zero.'))" />
          <FilNumberInput :ref="(el: unknown) => setFieldEl('end_at_step', el)"
            v-model="endAtStep" :min="-1" :max="10000" :step="1" :disabled="isLinked('end_at_step')"
            :label="t('ksp_end_at_step', 'End step')" inline-label
            :title="linkedTip('end_at_step', t('ks_end_at_step', 'Stop before this transition. -1 runs to the end.'))" />
          <FilToggle :ref="(el: unknown) => setFieldEl('keep_leftover_noise', el)"
            v-model="keepLeftoverNoise" :disabled="isLinked('keep_leftover_noise')"
            :label="t('ksp_keep_leftover_noise', 'Keep leftover noise')"
            :title="linkedTip('keep_leftover_noise', t('ks_keep_leftover_noise', 'Keep the final sigma for another sampler. Turn off to end the pass at zero.'))" />
        </div>
      </div>
    </Transition>
  </div>
</template>

<style>
/* Nodes 2.0 keeps the previous output mounted during the next run.
   Hide only its region while the sibling live frame is present. */
.lg-node[data-node-type="FiLKSampler"] [data-media-region]:has(~ img[src^="blob:"]) {
  display: none !important;
}

/* Recent Vue Nodes wrap each native control in one grid cell. Keep its
   connection point and label, with editing handled by the FiL panel. */
.lg-node:has(.fil-ks-root) .lg-node-widget[data-widget-name]:not([data-stage-socket]):has(> [data-part="row-slot"]):not(:has(.fil-vue-host)) {
  min-height: 16px !important;
  align-items: center;
  & > :not([data-part="row-slot"]) { display: none !important; }
  &::after { content: attr(data-widget-name); padding-left: 2px; }
}
</style>

<style scoped>
/* Container surface comes from the shared `.fil-node-shell [class$="-root"]`
 * rule in styles/brand.ts — keep only layout here. */
.fil-ks-root { width: 100%; box-sizing: border-box; min-width: 0; display: flex; flex-direction: column; gap: var(--fil-node-gap); padding: var(--fil-node-pad);
  color: var(--fil-text); font-family: ui-sans-serif, system-ui, sans-serif; }
.fil-ks-root.is-modern {
  --fil-ks-accent: var(--fil-ui-accent);
  --fil-ks-label: 65px;
  --fil-ks-field: var(--fil-ui-panelAlt);
  --fil-ks-muted: var(--fil-ui-muted);
  --fil-label-col: var(--fil-ks-label);
  gap: 4px;
  padding: 4px 12px 10px;
  background: var(--fil-ui-panel);
  color: #fff;
  font: 400 12px/1.35 "Segoe UI Variable Text", "Segoe UI", sans-serif;
}
.fil-ks-caption { color: var(--fil-ks-muted); }
.fil-ks-root.is-modern:lang(ru) { --fil-ks-label: 94px; }
.fil-ks-advanced { display: grid; grid-template-rows: 1fr; }
.fil-ks-advanced-fields { display: flex; flex-direction: column; min-height: 0; gap: var(--fil-node-gap); }
.fil-ks-root.is-modern :deep(.fil-ks-advanced-header) {
  min-height: 26px;
  padding: 0 8px 0 0;
  border-top: 1px solid var(--fil-ui-line);
  border-radius: 0;
  background: transparent;
  color: #f5f5f5;
  font-size: 12px;
  text-transform: none;
  letter-spacing: normal;
}
.fil-ks-root.is-modern :deep(.fil-ks-advanced-header .fil-w-section-arrow) { display: none; }
.fil-ks-root.is-modern :deep(.fil-ks-advanced-header)::after {
  content: "";
  width: 5px;
  height: 5px;
  margin-inline-start: auto;
  border-right: 1px solid currentColor;
  border-bottom: 1px solid currentColor;
  transform: translateY(1px) rotate(225deg);
}
.fil-ks-root.is-modern :deep(.fil-ks-advanced-header.collapsed)::after {
  transform: translateY(-2px) rotate(45deg);
}
.fil-ks-root.is-modern :deep([data-fil-field="denoise"]) {
  border-top: 1px solid var(--fil-ui-line);
  padding-top: 4px;
}
@media (prefers-reduced-motion: no-preference) {
  :root:not([data-fil-motion="off"]) .fil-ks-fold-enter-active {
    transition: grid-template-rows 205ms cubic-bezier(.22, 1, .36, 1), opacity 205ms ease-out;
  }
  :root:not([data-fil-motion="off"]) .fil-ks-fold-leave-active {
    transition: grid-template-rows 175ms ease-in-out, opacity 175ms ease-in-out;
  }
  :root:not([data-fil-motion="off"]) :is(.fil-ks-fold-enter-active, .fil-ks-fold-leave-active)
    > .fil-ks-advanced-fields { overflow: clip; }
  :root:not([data-fil-motion="off"]) :is(.fil-ks-fold-enter-from, .fil-ks-fold-leave-to) {
    grid-template-rows: 0fr;
    opacity: 0;
  }
  :root:not([data-fil-motion="off"]) .fil-ks-root.is-modern :deep(.fil-ks-advanced-header)::after {
    transition: transform 155ms ease-out;
  }
}
.fil-ks-seed {
  display: grid;
  grid-template-columns: clamp(36px, 100% - 216px, var(--fil-ks-label)) minmax(0, 1fr);
  align-items: center;
}
.fil-ks-seed-field {
  display: flex;
  align-items: center;
  min-width: 0;
  background: var(--fil-ks-field);
  box-shadow: inset 0 0 0 1px var(--fil-ui-hover);
  border-radius: 5px;
  padding-inline-end: 3px;
}
.fil-ks-seed-field :deep(.fil-w-num-wrap) {
  height: 27px;
  flex: 1;
  min-width: 0;
  background: none;
  border: none;
}
.fil-ks-seed-field:focus-within { outline: 1px solid var(--fil-ks-accent); outline-offset: -1px; }
.fil-ks-seed-field :deep(.fil-w-num-center) { order: -1; min-width: 0; }
.fil-ks-seed-field :deep(.fil-w-num) { text-align: left; padding-inline: 8px; }
.fil-ks-seed-field :deep(.fil-w-num-arrow) { width: 16px; font-size: 0; }
.fil-ks-seed-field :deep(.fil-w-num-arrow)::before { font-size: 13px; content: "−"; }
.fil-ks-seed-field :deep(.fil-w-num-arrow-right)::before { content: "+"; }
.fil-ks-seed-mode { flex: 0 0 29px; width: 29px; }
.fil-ks-seed-mode :deep(.fil-combo-trigger) {
  padding: 1px 3px;
  min-height: 20px;
  border-radius: 4px;
  color: var(--fil-ks-accent);
  background: var(--fil-ui-hover);
  gap: 2px;
}
.fil-ks-seed-mode :deep(.fil-icon) { width: 12px !important; height: 12px !important; }
.fil-ks-seed-mode[data-seed-mode="fixed"] {
  --mode-icon: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m3 3 18 18M10.4 10.4 4 17l-1 4 4-1 6.6-6.4M13.5 7.5l4.3-4.3a1.8 1.8 0 0 1 2.5 0l.5.5a1.8 1.8 0 0 1 0 2.5l-4.3 4.3'/%3E%3C/svg%3E");
}
.fil-ks-seed-mode[data-seed-mode="randomize"] {
  --mode-icon: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M18 3l3 3-3 3m0 6 3 3-3 3M3 6h3c6 0 6 12 12 12h3M3 18h3c2 0 3-1 4-3m4-6c1-2 2-3 4-3h3'/%3E%3C/svg%3E");
}
.fil-ks-seed-mode:is([data-seed-mode="fixed"], [data-seed-mode="randomize"]) :deep(.fil-icon) {
  mask: var(--mode-icon) center / contain no-repeat;
  background: currentColor;
}
.fil-ks-seed-mode:is([data-seed-mode="fixed"], [data-seed-mode="randomize"]) :deep(.fil-icon svg) { visibility: hidden; }
.fil-ks-seed-mode :deep(.fil-combo-trigger-label) {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
.fil-ks-root.is-modern :deep(.fil-ks-choice) {
  display: grid;
  grid-template-columns: var(--fil-ks-label) minmax(0, 1fr);
  align-items: center;
  gap: 0;
}
.fil-ks-root.is-modern :deep(.fil-ks-choice .fil-combo-label) {
  color: var(--fil-ks-muted);
  padding-inline: 0;
}
.fil-ks-root.is-modern :deep(.fil-ks-choice .fil-combo-trigger) {
  min-width: 0;
  height: 28px;
  gap: 0;
  background: var(--fil-ks-field);
  border-color: var(--fil-ui-hover);
  padding-inline: 7px;
  border-radius: 5px;
}
.fil-ks-root.is-modern :deep(.fil-ks-choice .fil-combo-trigger.open:not(:focus-visible)) {
  border-color: #454545;
  outline: none;
}
.fil-ks-root.is-modern :deep(.fil-ks-choice .fil-combo-trigger-label) { text-align: left; font-weight: 600; }
.fil-ks-root.is-modern :deep(.fil-ks-choice .fil-combo-chevron) {
  width: 5px;
  height: 5px;
  margin-inline-end: 2px;
  border-right: 1px solid currentColor;
  border-bottom: 1px solid currentColor;
  font-size: 0;
  transform: translateY(-2px) rotate(45deg);
}
.fil-ks-root.is-modern :deep(.fil-ks-choice .open .fil-combo-chevron) {
  color: var(--fil-ks-accent);
  transform: translateY(1px) rotate(225deg);
}
</style>
