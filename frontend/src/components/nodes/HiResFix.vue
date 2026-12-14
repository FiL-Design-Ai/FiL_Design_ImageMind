<script setup lang="ts">
/** FiLHighResFix — HighRes-fix script controls (mirrors nodes/node_hiresfix.py).
 * Latent/pixel/controlnet fields show/hide reactively — this replaces the
 * widgethider.js behaviour of the original efficiency-nodes node. */
import { computed, watch } from "vue";
import { FilSlider, FilNumberInput, FilSelect, FilSegmented, FilSeedRow, FilSection } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { toast } from "@/stores/toastStore";
import { clampSeed, findFilWidget, randomSeed } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { HIRESFIX_SOCKET_INPUTS } from "@/nodes2/nodes/hiresfix";
import type { FilNodeState } from "@/nodes2/filState";

const props = defineProps<{ state: FilNodeState }>();
const { t, state: panelLocale } = useI18n();

// These fields can also be driven from the graph. The dots are lined up with
// their fields so it is obvious which socket feeds which, and a field with a
// wire attached is marked read-only — typing there would be overwritten by the
// link when the prompt is queued.
const { setFieldEl, isLinked } = useWidgetSockets(props.state, HIRESFIX_SOCKET_INPUTS);

// A linked seed input owns the seed: the source choice and the random/fixed
// pills would edit a value the link overwrites at queue time, so they gray
// out exactly like stock ComfyUI grays a linked seed widget.
const seedLinked = computed(() => isLinked("seed"));

function numberField(name: string, fallback: number) {
  return computed({
    get: () => {
      const value = Number(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback);
      return Number.isFinite(value) ? value : fallback;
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

// Collapse state lives in `state.ui`, same as Optic Scanner's sections, so it
// survives a workflow save/load. Undefined means the user has never touched it
// — the section starts closed on a fresh node.
function isCollapsed(section: string): boolean {
  const stored = (props.state.ui as Record<string, unknown>)[`collapsed_${section}`];
  return stored === undefined ? true : Boolean(stored);
}
function setCollapsed(section: string, collapsed: boolean) {
  (props.state.ui as Record<string, unknown>)[`collapsed_${section}`] = collapsed;
}

function comboOptions(name: string, fallback: string[]): string[] {
  const node = props.state.node;
  const w = node ? findFilWidget(node, name) : null;
  const vals = (w as { options?: { values?: unknown } } | null)?.options?.values;
  return Array.isArray(vals) && vals.length ? (vals as string[]) : fallback;
}

const upscaleType = stringField("upscale_type", "auto");
const hiresCkpt = stringField("hires_ckpt_name", "(use same)");
const latentUpscaler = stringField("latent_upscaler", "nearest-exact");
const pixelUpscaler = stringField("pixel_upscaler", "");
const upscaleBy = numberField("upscale_by", 1.25);
const useSameSeed = boolField("use_same_seed", true);
const denoise = numberField("denoise", 0.56);
const hiresSteps = numberField("hires_steps", 12);
const iterations = numberField("iterations", 1);
const useControlnet = boolField("use_controlnet", false);
const controlNetName = stringField("control_net_name", "");
const strength = numberField("strength", 1.0);
const preprocessor = stringField("preprocessor", "none");

const ckptOptions = computed(() => comboOptions("hires_ckpt_name", ["(use same)"]));
const latentMethods = ["nearest-exact", "bilinear", "area", "bicubic", "bislerp"];
const pixelOptions = computed(() => comboOptions("pixel_upscaler", ["(none)"]));
const controlNetOptions = computed(() => comboOptions("control_net_name", ["(none)"]));
const preprocessorOptions = computed(() => comboOptions("preprocessor", ["none", "canny"]));

const autoUpscale = computed(() => upscaleType.value === "auto");
const showLatent = computed(() => autoUpscale.value || upscaleType.value === "latent");
const showPixel = computed(() => upscaleType.value !== "latent");
const showResample = computed(() => upscaleType.value !== "pixel");

const effectiveScale = computed(() => {
  const scale = Math.pow(upscaleBy.value, Math.max(1, iterations.value));
  return scale.toFixed(2);
});

const denoiseByMode: Record<string, number | undefined> = { latent: 0.56, pixel: 0.35, both: 0.45 };

// Apply mode defaults only on clicks. Workflow restore updates the state directly.
function setUpscaleType(newType: string) {
  if (newType === upscaleType.value) return;
  upscaleType.value = newType;
  const defaultDenoise = denoiseByMode[newType];
  if (defaultDenoise !== undefined && !isLinked("denoise")) {
    denoise.value = defaultDenoise;
  }
}

// Own-seed block — mirrors FiLOpticScanner's bottom seed row (random/fixed
// mode + readout + Use last/New fixed pills). Randomization is driven by
// ComfyUI core's native `control_after_generate` on the hidden seed widget
// (verified: core randomizes it each queue even while hidden) — the
// graphToPrompt hook doesn't fire on queue in this frontend version.
const seedMode = computed({
  get: () => ((props.state.nodeState.seed_mode as "random" | "fixed") ?? "random"),
  set: (v: "random" | "fixed") => { props.state.nodeState.seed_mode = v; },
});
/** The node's own seed widget — the range a fixed seed has to fit into. */
function seedWidget() {
  return props.state.node ? findFilWidget(props.state.node, "seed") : undefined;
}
const seedValue = computed({
  get: () => {
    const raw = Number(props.state.nodeState.seed ?? 0);
    return Number.isFinite(raw) ? raw : 0;
  },
  // Belt and braces. This used to say the createSyncedNodeState mirror could
  // not reach the seed widget, because its `value` is a prototype accessor tied
  // to control_after_generate's linked-widget machinery. Measured against a
  // live ComfyUI 1.47.10 on 2026-08-02: the accessor has a working setter and
  // the mirror does reach it here. The direct write is kept — it costs nothing
  // and a fixed seed that silently fails to queue is expensive — but do not
  // copy it into a new panel believing the mirror is broken. It is not.
  set: (v: number) => {
    const w = seedWidget();
    const value = clampSeed(v, w);
    props.state.nodeState.seed = value;
    if (w) w.value = value;
  },
});
const seedDisplay = computed(() => (seedMode.value === "fixed" ? `${seedValue.value}` : panelLocale.lang === "ru" ? "Случайно" : "random"));

// Point core's seed control at the mode the panel wants:
//   same-seed OR own+fixed → "fixed": seed stays put; in same-seed mode the
//     backend also pins the packed seed to 0, so FiLKSampler's cache stays
//     warm and re-queuing a fixed base seed doesn't re-sample.
//   own+random → "randomize": core draws a fresh seed into the hidden widget
//     every queue, so the hires pass actually varies.
watch([useSameSeed, seedMode], ([same, mode]) => {
  const node = props.state.node;
  const ctrl = node ? findFilWidget(node, "control_after_generate") : null;
  if (ctrl) ctrl.value = (same === "ON" || mode === "fixed") ? "fixed" : "randomize";
}, { immediate: true });

function setRandomSeed() {
  seedMode.value = "random";
}
function useLastSeed() {
  // After a random queue the last value core drew lives on the native seed
  // widget; fall back to lastRunSeed if the graphToPrompt hook did populate it.
  const w = seedWidget();
  const last = w && Number.isFinite(Number(w.value)) ? Number(w.value) : props.state.lastRunSeed;
  if (last == null || !Number.isFinite(last)) {
    toast.warning(t("sd_no_last_seed", "No last-run seed recorded yet"));
    return;
  }
  seedValue.value = last;
  seedMode.value = "fixed";
}
function newFixedSeed() {
  seedValue.value = randomSeed(seedWidget(), seedValue.value);
  seedMode.value = "fixed";
}

// If an external link is connected to the "seed" socket, force own-seed mode so
// the seed row becomes visible and displays the connected status.
watch(seedLinked, (linked) => {
  if (linked && useSameSeed.value !== "OFF") {
    useSameSeed.value = "OFF";
  }
}, { immediate: true });
</script>

<template>
  <div class="fil-hrf-root">
    <div class="fil-hrf-role-bar" :title="t('hrf_role_script_tt', 'Configures upscale passes and passes the script into FiL KSampler\'s script input.')">
      <span class="fil-hrf-role-badge">⚡ {{ t('hrf_role_script', 'Script module for FiL KSampler') }}</span>
    </div>
    <FilSegmented class="fil-hrf-upscale-type" :options="['auto', 'latent', 'pixel', 'both']"
      :model-value="upscaleType" :label="t('lbl_upscale_type', '⬆️ Upscale type')"
      :title="t('hrf_upscale_type', 'Choose automatically or set an upscale mode manually.')"
      @update:model-value="setUpscaleType" />

    <div v-if="autoUpscale" class="fil-hrf-auto-note">
      <span class="fil-hrf-note-icon">ℹ️</span>
      <span class="fil-hrf-note-text">{{ t('hrf_auto_mode_note', 'Ideogram 4.6 upscales once in pixel space when Iterations is above 0. Connect a VAE. Without a pixel model, Auto uses Lanczos. Other models use latent upscale.') }}</span>
    </div>

    <template v-if="showLatent">
      <FilSelect :options="latentMethods" :model-value="latentUpscaler" inline-label
        :label="t('lbl_latent_up', '🌀 Latent upscaler')" :title="t('hrf_latent_up', 'Latent upscale method.')"
        @update:model-value="(v: string) => (latentUpscaler = v)" />
    </template>

    <template v-if="showPixel">
      <FilSelect :options="pixelOptions" :model-value="pixelUpscaler" inline-label
        :label="t('lbl_pixel_up', '🖼️ Pixel upscaler')" :title="t('hrf_pixel_up', 'Pixel upscale model (from upscale_models).')"
        @update:model-value="(v: string) => (pixelUpscaler = v)" />
    </template>

    <FilSlider :ref="(el: unknown) => setFieldEl('upscale_by', el)"
      :model-value="upscaleBy" :min="0.01" :max="8" :step="0.05" :label="t('lbl_upscale_by', '🔍 Upscale by')" inline-label
      :disabled="isLinked('upscale_by')"
      :title="isLinked('upscale_by') ? t('fld_linked_tt', 'Driven by the connected input — disconnect it to edit here.') : t('hrf_upscale_by', 'Upscale multiplier.')"
      @update:model-value="(v: number) => (upscaleBy = v)" />

    <div v-if="upscaleType === 'pixel'" class="fil-hrf-pixel-note">
      <span class="fil-hrf-note-icon">ℹ️</span>
      <span class="fil-hrf-note-text">{{ t('hrf_pixel_mode_note', 'Pure model upscale (no diffusion pass). Switch to "both" to enable denoise & re-sampling.') }}</span>
    </div>

    <template v-if="showResample">
      <FilSlider :ref="(el: unknown) => setFieldEl('denoise', el)"
        :model-value="denoise" :min="0" :max="1" :step="0.01" :label="t('lbl_hrf_denoise', '💧 Denoise')" inline-label
        :disabled="isLinked('denoise')"
        :title="isLinked('denoise') ? t('fld_linked_tt', 'Driven by the connected input — disconnect it to edit here.') : t('hrf_denoise', 'Denoise strength for the hires re-sample.')"
        @update:model-value="(v: number) => (denoise = v)" />

      <FilNumberInput :ref="(el: unknown) => setFieldEl('hires_steps', el)"
        v-model="hiresSteps" :min="1" :max="10000" :step="1" :disabled="isLinked('hires_steps')" inline-label
        :label="t('lbl_hires_steps', '🪜 Hires steps')"
        :title="isLinked('hires_steps') ? t('fld_linked_tt', 'Driven by the connected input — disconnect it to edit here.') : t('hrf_steps', 'Steps for the hires re-sample.')" />

      <div class="fil-iterations-row">
        <FilNumberInput v-model="iterations" :min="0" :max="5" :step="1" inline-label
          :label="t('lbl_iterations', '🔁 Iterations')" :title="t('hrf_iterations', 'How many upscale+resample passes to run.')" />
        <span v-if="!autoUpscale && iterations > 1" class="fil-effective-scale-badge" :title="t('hrf_total_scale_tt', 'Total cumulative upscale ratio across passes')">
          ⚡ {{ effectiveScale }}x {{ t('hrf_total_scale', 'Total') }}
        </span>
      </div>

      <div class="fil-seed-source-wrap" :ref="(el: unknown) => { if (useSameSeed === 'ON') setFieldEl('seed', el); }">
        <FilSegmented :options="['ON', 'OFF']" :option-labels="{ ON: '♻️ same seed', OFF: '🎲 own' }" :model-value="useSameSeed"
          :label="t('lbl_use_same_seed', '🌱 Seed source')" :disabled="seedLinked"
          :title="seedLinked ? t('fld_linked_tt', 'Driven by the connected input — disconnect it to edit here.') : t('hrf_same_seed', 'Reuse the samplers seed for the hires pass.')"
          @update:model-value="(v) => (useSameSeed = v as 'ON' | 'OFF')" />
      </div>

      <FilSeedRow
        v-if="useSameSeed === 'OFF'"
        class="fil-hrf-own-seed"
        :ref="(el: unknown) => setFieldEl('seed', el)"
        :display="seedDisplay"
        :mode="seedMode"
        :disabled="seedLinked"
        :field-aria-label="t('hrf_aria_seed_value', 'Hires seed value')"
        :field-title="seedMode === 'fixed' ? t('hrf_seed_locked', 'Locked hires seed') : t('hrf_seed_auto_random', 'Auto-random — a new hires seed is generated each run')"
        :labels="{
          random: t('hrf_seed_random', 'Random'),
          useLast: t('hrf_seed_use_last', 'Use last'),
          newFixed: t('hrf_seed_new_fixed', 'New fixed'),
        }"
        :titles="{
          random: t('hrf_seed_mode_tt', 'Random generates a new hires seed each run.'),
          useLast: props.state.lastRunSeed != null ? `${t('hrf_seed_use_last_prefix', `Reuse the last run's hires seed:`)} ${props.state.lastRunSeed}` : t('hrf_seed_use_last_tt', 'Reuse the hires seed from the last executed run.'),
          newFixed: t('hrf_seed_new_fixed_tt', 'Generate a new random fixed hires seed.'),
        }"
        @input-seed="(v: number) => (seedValue = v)"
        @random="setRandomSeed"
        @use-last="useLastSeed"
        @new-fixed="newFixedSeed"
      />

      <!-- Nine rows always on screen made the node the tallest in the pack, and
           five of them are set once and never touched again. Same collapsible
           section Optic Scanner uses, collapsed by default: the everyday
           controls stay in view, the rest is one click away. (Iterations used
           to live in here too — pulled back out, it is an everyday control.) -->
      <FilSection
        :title="t('hrf_sec_advanced', 'ADVANCED')"
        :model-value="isCollapsed('advanced')"
        @update:model-value="(v: boolean) => setCollapsed('advanced', v)"
      />
      <template v-if="!isCollapsed('advanced')">
        <FilSelect :options="ckptOptions" :model-value="hiresCkpt" inline-label
          :label="t('lbl_hires_ckpt', '📦 Hires checkpoint')" :title="t('hrf_ckpt', 'Checkpoint for the hires pass. (use same) reuses the base model.')"
          @update:model-value="(v: string) => (hiresCkpt = v)" />
        <FilSegmented :options="['ON', 'OFF']" :option-labels="{ ON: '🕹️ ON', OFF: 'OFF' }" :model-value="useControlnet"
          :label="t('lbl_use_cn', '🕹️ Use ControlNet')"
          :title="t('hrf_use_cn', 'Guide the hires pass with a ControlNet. Tile ControlNets work without a preprocessor.')"
          @update:model-value="(v) => (useControlnet = v as 'ON' | 'OFF')" />
        <template v-if="useControlnet === 'ON'">
          <FilSelect :options="controlNetOptions" :model-value="controlNetName" inline-label
            :label="t('lbl_cn_name', '🧩 ControlNet model')" :title="t('hrf_cn_name', 'ControlNet model to apply.')"
            @update:model-value="(v: string) => (controlNetName = v)" />
          <FilSlider :model-value="strength" :min="0" :max="10" :step="0.01" :label="t('lbl_cn_strength', '💪 Strength')" inline-label
            :title="t('hrf_cn_strength', 'ControlNet strength.')" @update:model-value="(v: number) => (strength = v)" />
          <FilSegmented :options="preprocessorOptions" :option-labels="{ none: '🚫 none', canny: '🪞 canny' }"
            :model-value="preprocessor" :label="t('lbl_cn_preproc', '🧪 Preprocessor')"
            :title="t('hrf_cn_preproc', `Preprocess the ControlNet hint image. 'none' feeds the raw upscaled image (right for tile ControlNets).`)"
            @update:model-value="(v: string) => (preprocessor = v)" />
        </template>
      </template>
    </template>
  </div>
</template>

<style scoped>
/* Container surface comes from the shared `.fil-node-shell [class$="-root"]`
 * rule in styles/brand.ts — keep only layout here. */
.fil-hrf-root { width: 100%; box-sizing: border-box; min-width: 0; display: flex; flex-direction: column; gap: var(--fil-node-gap); padding: var(--fil-node-pad);
  color: var(--fil-text); font-family: ui-sans-serif, system-ui, sans-serif; }

.fil-hrf-role-bar {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  margin-bottom: 2px;
}

.fil-hrf-role-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--fil-accent) 15%, transparent);
  color: var(--fil-accent-text);
  border: 1px solid color-mix(in srgb, var(--fil-accent) 30%, transparent);
  letter-spacing: 0.02em;
}

.fil-seed-source-wrap {
  width: 100%;
}

.fil-iterations-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}
.fil-iterations-row :deep(.fil-w-num-input) {
  flex: 1;
}

.fil-effective-scale-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 7px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--fil-accent) 20%, transparent);
  color: var(--fil-accent-text);
  border: 1px solid color-mix(in srgb, var(--fil-accent) 40%, transparent);
  white-space: nowrap;
  flex-shrink: 0;
}

.fil-hrf-upscale-type {
  grid-template-columns: minmax(0, 1fr);
}
.fil-hrf-upscale-type :deep(.fil-w-pill) {
  grid-column: 1;
}

.fil-hrf-auto-note,
.fil-hrf-pixel-note {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 6px 8px;
  border-radius: 4px;
  background: color-mix(in srgb, var(--fil-text) 5%, transparent);
  border: 1px dashed color-mix(in srgb, var(--fil-text) 20%, transparent);
  font-size: 11px;
  line-height: 1.35;
  color: color-mix(in srgb, var(--fil-text) 75%, transparent);
}

.fil-hrf-note-icon {
  flex-shrink: 0;
  font-size: 12px;
}

.fil-hrf-own-seed {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.fil-hrf-own-seed :deep(.fil-w-seedrow-field) {
  grid-column: 1 / -1;
  width: 100%;
}
</style>
