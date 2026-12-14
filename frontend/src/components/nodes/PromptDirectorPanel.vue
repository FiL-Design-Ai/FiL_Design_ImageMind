<script setup lang="ts">
/**
 * FiLPromptDirector — instruction + source prompt on top, both wireable;
 * language and the seed row below (mirrors nodes/node_prompt_director.py).
 *
 * The two textareas are the whole point of the node, so they lead the panel —
 * the seed and its control_after_generate companion are hidden natively and
 * live at the bottom, the same way Noise Control renders its seed.
 * The assist column beside the instruction field is the shared AssistColumn.
 */
import { computed } from "vue";
import { FilTextArea, FilSegmented, FilNumberInput, FilSelect, AssistColumn } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { toast } from "@/stores/toastStore";
import { findFilWidget } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { DIRECTOR_SOCKET_INPUTS } from "@/nodes2/nodes/prompt_director";
import type { FilNodeState } from "@/nodes2/filState";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

const { setFieldEl, isLinked } = useWidgetSockets(props.state, DIRECTOR_SOCKET_INPUTS,
  ["seed", "control_after_generate", "mode", "camera_motion", "language"]);
const linkedTip = (name: string, own: string) =>
  isLinked(name) ? t("fld_linked_tt", "Driven by the connected input — disconnect it to edit here.") : own;

function stringField(name: string, fallback: string) {
  return computed({
    get: () => String(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback),
    set: (v: string) => { props.state.nodeState[name] = v; },
  });
}
function numberField(name: string, fallback: number) {
  return computed({
    get: () => {
      const raw = Number(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback);
      return Number.isFinite(raw) ? raw : fallback;
    },
    set: (v: number) => { props.state.nodeState[name] = v; },
  });
}

function comboOptions(name: string, fallback: string[]): string[] {
  const node = props.state.node;
  const w = node ? findFilWidget(node, name) : null;
  const vals = (w as { options?: { values?: unknown } } | null)?.options?.values;
  return Array.isArray(vals) && vals.length ? (vals as string[]) : fallback;
}

const instruction = stringField("instruction", "");
const sourcePrompt = stringField("source_prompt", "");
const language = stringField("language", "en");
const seed = numberField("seed", 0);
const controlAfterGenerate = stringField("control_after_generate", "fixed");
const mode = stringField("mode", "DiT Image (Static)");
const cameraMotion = stringField("camera_motion", "Auto / Freeform");

const languageOptions = computed(() => comboOptions("language", ["en", "ru", "zh"]));
const controlOptions = computed(() => comboOptions("control_after_generate", ["fixed", "increment", "decrement", "randomize"]));
const modeOptions = computed(() => comboOptions("mode", ["DiT Image (Static)", "Video (Wan2.1 / Hunyuan / LTX)"]));
// Compact labels only. The graph and API still use the full schema values.
const MODE_LABELS = {
  "DiT Image (Static)": "DiT Image",
  "Video (Wan2.1 / Hunyuan / LTX)": "Video",
};
const cameraMotionOptions = computed(() => comboOptions("camera_motion", [
  "Auto / Freeform",
  "Static / Locked-off",
  "Smooth Pan Left/Right",
  "Tilt Up/Down",
  "Dolly In / Push-in",
  "Dolly Out / Pull-back",
  "Crane / Pedestal Rise",
  "Tracking / Follow Shot",
  "Orbit 360",
  "POV / First-Person",
  "FPV Drone Flythrough",
  "Handheld Shaky-cam",
]));
const isVideoMode = computed(() => mode.value.toLowerCase().includes("video"));
function warnInvalidSeed() {
  toast.warning(t("pdp_seed_range", "Enter an integer from 0 to 9007199254740991. The previous value was kept."));
}
// Two-letter codes are what the widget stores and what the backend interpolates
// into the language rule; the flags are display only.
const LANGUAGE_LABELS = computed(() => ({ en: t("pda_lang_en", "🇬🇧 English"), ru: t("pda_lang_ru", "🇷🇺 Russian"), zh: "🇨🇳 中文" }));
</script>

<template>
  <div class="fil-pd-root">
    <!-- No labels: the placeholders say what each box is for, and keep
         FilTextArea on its single-root path where `$el` IS the textarea —
         which is what `setFieldEl` anchors the socket dot to. -->
    <div class="fil-pd-instruction-row">
      <FilTextArea data-fil-field="instruction" :ref="(el: unknown) => setFieldEl('instruction', el)"
        v-model="instruction" :rows="3" toolbar :linked="isLinked('instruction')"
        :placeholder="t('pdp_instruction_ph', 'What to change: style, light, medium… e.g. “make it photorealistic, like a real photo”')"
        :title="linkedTip('instruction', t('pdp_instruction_tt', 'The instruction is the only creative direction the LLM follows. Type it or wire a STRING link.'))" />
      <AssistColumn v-model="instruction" :state="state" :editable="!isLinked('instruction')" context="instruction" />
    </div>

    <FilTextArea data-fil-field="source_prompt" :ref="(el: unknown) => setFieldEl('source_prompt', el)" class="fil-pd-grow"
      v-model="sourcePrompt" :rows="4" toolbar :linked="isLinked('source_prompt')"
      :placeholder="t('pdp_source_ph', 'The prompt to rewrite — type it or wire a STRING link…')"
      :title="linkedTip('source_prompt', t('pdp_source_tt', 'The existing prompt the LLM rewrites. A wired link overrides this field.'))" />

    <FilSegmented v-model="mode" :options="modeOptions" :option-labels="MODE_LABELS" :disabled="isLinked('mode')"
      :label="t('pdp_mode', '🎬 Mode')"
      :title="t('pdp_mode_tt', 'Generation target: DiT Static Image or Kinetic Video prompt.')" />

    <FilSelect v-if="isVideoMode || isLinked('camera_motion')" v-model="cameraMotion" :options="cameraMotionOptions" inline-label
      :disabled="isLinked('camera_motion')"
      :label="t('pdp_camera_motion', '🎥 Camera')"
      :title="t('pdp_camera_motion_tt', 'Enforced camera trajectory for video generation.')" />

    <FilSegmented v-model="language" :options="languageOptions" :option-labels="LANGUAGE_LABELS" :disabled="isLinked('language')"
      :label="t('pdp_language', '🌐 Language')"
      :title="t('pdp_language_tt', 'Language of the finished prompt.')" />

    <FilNumberInput :ref="(el: unknown) => setFieldEl('seed', el)"
      v-model="seed" seed-action :seed-mode-linked="isLinked('control_after_generate')" @new-fixed="controlAfterGenerate = 'fixed'" :min="0" :max="Number.MAX_SAFE_INTEGER" :step="1" inline-label safe-integer
      :disabled="isLinked('seed')"
      @invalid-integer="warnInvalidSeed"
      :label="t('pdp_seed', '🌱 Seed')"
      :title="linkedTip('seed', t('pdp_seed_tt', 'Fixed seed reuses the cached answer (instant, no API call); a new seed asks the model for a fresh variant.'))" />

    <FilSelect :ref="(el: unknown) => setFieldEl('control_after_generate', el)"
      v-model="controlAfterGenerate" :options="controlOptions" inline-label
      :disabled="isLinked('control_after_generate')"
      :label="t('pdp_after_generate', '🔁 After generate')"
      :title="linkedTip('control_after_generate', t('pdp_after_generate_tt', 'What ComfyUI does to the seed once the run finishes.'))" />
  </div>
</template>

<style scoped>
/* Container surface comes from the shared `.fil-node-shell [class$="-root"]`
 * rule in styles/brand.ts — keep only layout here. */
.fil-pd-root { width: 100%; box-sizing: border-box; min-width: 0; display: flex; flex-direction: column; gap: var(--fil-node-gap); padding: var(--fil-node-pad);
  color: var(--fil-text); font-family: ui-sans-serif, system-ui, sans-serif;
  /* `growable: true` in nodes2/prompt_director.ts gives the host an explicit
   * height (content + whatever the user dragged on top); filling it here is
   * what hands the slack to the two flex:1 fields below. Outside growable
   * mode the host is height:auto, so the percentage resolves to auto — inert. */
  height: 100%; }

/* The two text fields share the node's spare height when stretched. */
.fil-pd-grow { flex: 1 1 auto; min-height: 40px; height: auto; }

/* Instruction field + the assist column: the field keeps its full width minus
 * the 24px button stack, same geometry as the signed-off mockup. The row's
 * default align-items:stretch grows the textarea; the column centers itself. */
.fil-pd-instruction-row { display: flex; gap: 6px; min-width: 0; flex: 1 1 auto; min-height: 0; }
.fil-pd-instruction-row > :first-child { flex: 1; min-width: 0; height: auto; }
</style>
