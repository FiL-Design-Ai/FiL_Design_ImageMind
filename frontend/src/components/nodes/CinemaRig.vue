<script setup lang="ts">
import { computed, ref } from "vue";
import { NODE_CONTRACTS } from "@/api/contracts";
import { FilSection, FilTextArea, FilSegmented, FilSelect, FilToggle } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { findFilWidget } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { CINEMA_RIG_SOCKET_INPUTS } from "@/nodes2/nodes/cinema_rig";
import type { FilNodeState } from "@/nodes2/filState";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

const { setFieldEl, isLinked } = useWidgetSockets(props.state, CINEMA_RIG_SOCKET_INPUTS, ["config"]);
const contract = NODE_CONTRACTS.FiLCinemaRig.inputs;
const widgets = [...contract.required, ...contract.optional];

function widgetDefault(name: string) {
  return widgets.find((widget) => widget.name === name)?.default;
}

function stringField(name: string) {
  return computed({
    get: () => String(props.state.nodeState[name] ?? props.state.initialValues[name] ?? widgetDefault(name) ?? ""),
    set: (v: string) => { props.state.nodeState[name] = v; },
  });
}

function boolField(name: string, fallback: boolean) {
  return computed<"ON" | "OFF">({
    get: () => ((props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback) ? "ON" : "OFF"),
    set: (v: "ON" | "OFF") => { props.state.nodeState[name] = v === "ON"; },
  });
}

function comboOptions(name: string): string[] {
  const node = props.state.node;
  const w = node ? findFilWidget(node, name) : null;
  const vals = (w as { options?: { values?: unknown } } | null)?.options?.values;
  const widget = widgets.find((spec) => spec.name === name);
  return Array.isArray(vals) && vals.length ? (vals as string[]) : widget?.values ?? widget?.options ?? [];
}

const scenePrompt = stringField("scene_prompt");
const mode = stringField("mode");
const setupMode = stringField("setup_mode");
const camera = stringField("camera");
const lens = stringField("lens");
const focalLength = stringField("focal_length");
const aperture = stringField("aperture");
const cameraAngle = stringField("camera_angle");
const shotFraming = stringField("shot_framing");
const cameraMovement = stringField("camera_movement");
const lightingSetup = stringField("lighting_setup");
const opticsFilter = stringField("optics_filter");
const directorPreset = stringField("director_preset");
const colorGrading = stringField("color_grading");
const enableGrading = boolField("enable_grading", true);
const polishMode = stringField("polish_mode");

const shotCollapsed = ref(true);
const cameraCollapsed = ref(true);
const finishCollapsed = ref(true);

const MODE_LABELS = computed<Record<string, string>>(() => ({
  "Original Shot": t("cr_mode_original", "New shot"),
  "Reshoot": t("cr_mode_reshoot", "Edit image"),
}));
const SETUP_LABELS = computed<Record<string, string>>(() => ({
  "Director Preset": t("cr_setup_preset", "Preset"),
  "Custom Hardware": t("cr_setup_custom", "Manual"),
}));
const POLISH_LABELS = computed<Record<string, string>>(() => ({
  "Deterministic (Fast)": t("cr_polish_fast", "Direct"),
  "LLM Polish (Gen-Rig)": t("cr_polish_llm", "LLM rewrite"),
}));

const isReshoot = computed(() => mode.value === "Reshoot");
const usesPresetDefaults = computed(() => setupMode.value === "Director Preset" && directorPreset.value !== "Custom Rig");
const usesLlm = computed(() => polishMode.value === "LLM Polish (Gen-Rig)");
const styleLabels = computed(() => ({ "Custom Rig": t("cr_custom_style", "No director style") }));

// Match assemble_rig(): a named preset neutralizes these values only when
// they equal the schema default. Show that meaning without rewriting saved widgets.
function presetLabels(name: string): Record<string, string> | undefined {
  if (!usesPresetDefaults.value) return;
  return { [String(widgetDefault(name))]: t("cr_from_preset", "Style only") };
}

const cameraSummary = computed(() => {
  if (!usesPresetDefaults.value) return camera.value;
  const overrides = [
    ["camera", camera.value],
    ["lens", lens.value],
    ["focal_length", focalLength.value],
    ["aperture", aperture.value],
    ["camera_movement", cameraMovement.value],
  ].some(([name, value]) => value !== widgetDefault(name) && value !== "Auto / Neutral");
  return overrides ? t("cr_camera_overrides", "Custom values") : t("cr_from_preset", "Style only");
});
const finishSummary = computed(() => usesLlm.value && !isLinked("config")
  ? t("cr_provider_missing_short", "Connect provider")
  : POLISH_LABELS.value[polishMode.value]);
</script>

<template>
  <div class="fil-cnr-root">
    <FilSegmented v-model="mode" :options="comboOptions('mode')" :option-labels="MODE_LABELS"
      :label="t('crp_mode', 'Scene')"
      :title="t('cr_mode_tt', 'Build a prompt for a new shot or instructions for an image editor.')" />

    <div :ref="(el: unknown) => setFieldEl('scene_prompt', el)" class="fil-cr-scene">
      <p v-if="isReshoot" class="fil-cr-note">
        {{ t('cr_scene_reshoot_tt', 'Send the reference image and rigged_prompt to your image-editing node. Scene text is ignored in this mode.') }}
      </p>
      <FilTextArea v-else v-model="scenePrompt" :rows="3" :linked="isLinked('scene_prompt')"
        :placeholder="t('crp_scene_placeholder', 'What is happening in the frame…')"
        :title="isLinked('scene_prompt')
          ? t('fld_linked_tt', 'Driven by the connected input — disconnect it to edit here.')
          : t('cr_scene_tt', 'Type the scene or connect a text node to scene_prompt.')" />
    </div>

    <FilSelect v-model="directorPreset" :options="comboOptions('director_preset')" inline-label hint-from-parens
      :option-labels="styleLabels"
      :label="t('crp_director', 'Look')"
      :title="t('cr_director_tt', 'Add a director or cinematographer’s visual style.')" />

    <FilSection v-model="shotCollapsed" :title="t('cr_section_shot', 'Framing & light')" />
    <div v-if="!shotCollapsed" class="fil-cr-controls">
      <FilSelect v-model="shotFraming" :options="comboOptions('shot_framing')" inline-label hint-from-parens
        :label="t('crp_framing', 'Framing')"
        :title="t('cr_framing_tt', 'How much of the subject and surroundings is in frame.')" />
      <FilSelect v-model="cameraAngle" :options="comboOptions('camera_angle')" inline-label hint-from-parens
        :label="t('crp_angle', 'Angle')"
        :title="t('cr_angle_tt', 'Camera angle and elevation relative to the subject.')" />
      <FilSelect v-model="lightingSetup" :options="comboOptions('lighting_setup')" inline-label hint-from-parens
        :label="t('crp_lighting', 'Lighting')"
        :title="t('cr_lighting_tt', 'Direction, softness and color of the light.')" />
    </div>

    <FilSection v-model="cameraCollapsed" :title="t('cr_section_camera', 'Camera & lens')" :summary="cameraSummary" />
    <div v-if="!cameraCollapsed" class="fil-cr-controls">
      <FilSegmented v-model="setupMode" :options="comboOptions('setup_mode')" :option-labels="SETUP_LABELS"
        :label="t('crp_setup_mode', 'Defaults')"
        :title="t('cr_setup_mode_tt', 'Preset uses style alone for default camera values. Manual includes them. Custom selections apply in either mode.')" />
      <p v-if="usesPresetDefaults" class="fil-cr-note">
        {{ t('cr_preset_note', 'Style only leaves that setting to the director style. Custom values still apply.') }}
      </p>
      <FilSelect v-model="camera" :options="comboOptions('camera')" :option-labels="presetLabels('camera')" inline-label hint-from-parens
        :label="t('crp_camera', 'Camera')"
        :title="t('cr_camera_tt', 'Camera body. Film bodies wrap the shot in analog stock language, digital in sensor language.')" />
      <FilSelect v-model="lens" :options="comboOptions('lens')" :option-labels="presetLabels('lens')" inline-label hint-from-parens
        :label="t('crp_lens', 'Lens')"
        :title="t('cr_lens_tt', 'Lens glass — spherical or anamorphic optical character.')" />
      <FilSelect v-model="focalLength" :options="comboOptions('focal_length')" :option-labels="presetLabels('focal_length')" inline-label hint-from-parens
        :label="t('crp_focal', 'Focal length')"
        :title="t('cr_focal_tt', 'From wide-angle perspective to telephoto compression.')" />
      <FilSelect v-model="aperture" :options="comboOptions('aperture')" :option-labels="presetLabels('aperture')" inline-label hint-from-parens
        :label="t('crp_aperture', 'Aperture')"
        :title="t('cr_aperture_tt', 'Aperture stop — how much of the frame holds focus.')" />
      <FilSelect v-model="cameraMovement" :options="comboOptions('camera_movement')" :option-labels="presetLabels('camera_movement')" inline-label hint-from-parens
        :label="t('crp_movement', 'Movement')"
        :title="t('cr_movement_tt', 'Camera movement and rig dynamics.')" />
      <FilSelect v-model="opticsFilter" :options="comboOptions('optics_filter')" inline-label hint-from-parens
        :label="t('crp_optics', 'Filter')"
        :title="t('cr_optics_tt', 'Lens filter, flares, or film grain texture.')" />
    </div>

    <FilSection v-model="finishCollapsed" :title="t('cr_section_finish', 'Color & output')" :summary="finishSummary" />
    <div v-if="!finishCollapsed" class="fil-cr-controls">
      <FilToggle v-model="enableGrading"
        :label="t('crp_grade_on', 'Color grade')"
        :title="t('cr_grade_on_tt', 'Add a separate color grade to the prompt. The director style can still describe color.')" />
      <FilSelect v-if="enableGrading === 'ON'" v-model="colorGrading" :options="comboOptions('color_grading')"
        :option-labels="presetLabels('color_grading')" inline-label hint-from-parens
        :label="t('crp_grade', 'Grade')"
        :title="t('cr_grade_tt', 'Color palette and finish.')" />

      <FilSegmented v-model="polishMode" :options="comboOptions('polish_mode')" :option-labels="POLISH_LABELS"
        :label="t('crp_polish', 'Text')"
        :title="t('cr_polish_tt', 'Direct assembles the prompt locally. LLM rewrite polishes the style, light, and color. The scene and camera settings are inserted directly.')" />
      <p v-if="usesLlm" class="fil-cr-note" role="status">
        {{ isLinked('config')
          ? t('cr_provider_connected', 'Provider connected. Only the visual treatment is sent for rewriting.')
          : t('cr_provider_missing', 'Connect Provider Loader → config to rewrite the visual treatment. Until then, the direct prompt is used.') }}
      </p>
    </div>

    <dl class="fil-cr-outputs">
      <div>
        <dt>rigged_prompt</dt>
        <dd>{{ isReshoot ? t('cr_output_edit', 'Editing instructions') : t('cr_output_prompt', 'Full shot prompt') }}</dd>
      </div>
      <div>
        <dt>rig_overlay</dt>
        <dd>{{ t('cr_output_overlay', 'Camera treatment only') }}</dd>
      </div>
    </dl>
  </div>
</template>

<style scoped>
/* Container surface comes from the shared `.fil-node-shell [class$="-root"]`
 * rule in styles/brand.ts — keep only layout here. */
.fil-cnr-root { width: 100%; box-sizing: border-box; min-width: 0; display: flex; flex-direction: column; gap: var(--fil-node-gap); padding: var(--fil-node-pad);
  color: var(--fil-text); font-family: ui-sans-serif, system-ui, sans-serif; }

.fil-cr-scene {
  min-width: 0;
}

.fil-cr-controls {
  display: grid;
  gap: var(--fil-node-gap);
  min-width: 0;
}

.fil-cr-note {
  box-sizing: border-box;
  margin: 0;
  padding: 6px 8px;
  border-inline-start: 2px solid var(--fil-accent-text);
  border-radius: 4px;
  background: var(--fil-surface-1);
  color: var(--fil-text);
  font-size: 11px;
  line-height: 1.4;
}

.fil-cr-outputs {
  display: grid;
  gap: 4px;
  margin: 2px 0 0;
  padding: 8px 0 0;
  border-top: 1px solid var(--fil-border);
  color: var(--fil-muted);
  font-size: 11px;
  line-height: 1.3;
}

.fil-cr-outputs div {
  display: grid;
  grid-template-columns: minmax(0, 100px) minmax(0, 1fr);
  gap: 8px;
}

.fil-cr-outputs dt {
  font-family: var(--fil-font-mono, monospace);
  color: var(--fil-accent-text);
}

.fil-cr-outputs dd {
  margin: 0;
}
</style>
