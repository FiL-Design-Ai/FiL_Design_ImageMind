<script setup lang="ts">
import { computed, ref } from "vue";
import FilButton from "../FilButton.vue";
import ScannerEvidenceFields from "./ScannerEvidenceFields.vue";
import ScannerExtent from "./ScannerExtent.vue";
import { focusSource, sourceKey, useSceneConflicts, type SceneEffects, type SceneOptions } from "./useSceneConflicts";
import { useI18n } from "@/composables/useI18n";

type DetailField = "observed" | "surface" | "skin_boundary";
type SceneField = "framing" | "subject" | "composition" | "pose" | "occlusions" | "lighting" | "source_medium" | "medium_evidence";
type Fragment = { field: string; text: string };
type BoxPair = {box:number[];mirrored_box:number[];user_box?:number[] | null};
type SavedMap = {
  scene: Record<SceneField, string | null> & {
    schema_version: number;
    width?: number; height?: number;
    details: (Record<DetailField, string | null> & { id: string })[];
  };
  source?: unknown;
  positions?: Record<string,BoxPair & {parts?:Record<string,BoxPair>}>;
  photographic_treatments?: Record<string, { observation: string | null; rendering: string; basis: string }>;
};

const props = defineProps<{
  value: string; previous: string; fragments: Fragment[][]; agent: string; focus: string;
  options?: SceneOptions; queuedEffects?: SceneEffects;
}>();
const emit = defineEmits<{ change: [value: string]; read: []; restore: [] }>();
const { t } = useI18n();
const selected = ref("");
const pending = computed(() => props.value.startsWith("read:"));
const saved = computed<SavedMap | null>(() => {
  try {
    const data = JSON.parse(pending.value ? props.previous : props.value) as SavedMap;
    if (data?.scene?.schema_version === 3 && Array.isArray((data.scene as unknown as {elements:unknown}).elements)) return data;
    return [1, 2].includes(data?.scene?.schema_version) && Array.isArray(data.scene.details) ? data : null;
  } catch {
    return null;
  }
});
const fields = computed<{ key: SceneField; label: string }[]>(() => [
  { key: "framing", label: t("scn_map_framing", "Framing") }, { key: "subject", label: t("scn_map_subject", "Subject") },
  { key: "composition", label: t("scn_map_composition", "Composition") }, { key: "pose", label: t("scn_map_pose", "Pose") },
  { key: "occlusions", label: t("scn_map_occlusions", "Occlusions") }, { key: "lighting", label: t("scn_map_lighting", "Lighting") },
  ...mediumFields.value,
]);
const mediumFields = computed<{ key: SceneField; label: string }[]>(() => saved.value?.scene.schema_version === 2 ? [
  { key: "source_medium", label: t("scn_map_source_medium", "Source medium") }, { key: "medium_evidence", label: t("scn_map_medium_evidence", "Visible medium cues") },
] : []);
const detailFields = computed<{ key: DetailField; label: string }[]>(() => [
  { key: "observed", label: t("scn_map_observed", "Observation") }, { key: "surface", label: t("scn_map_surface", "Surface") },
  { key: "skin_boundary", label: t("scn_map_skin_boundary", "Skin boundary") },
]);
const editor = ref<HTMLDetailsElement>();
const { issues, marked, status, retry, effects } = useSceneConflicts(() =>
  saved.value && !pending.value ? { scene_map: props.value, agent: props.agent, focus: props.focus, options: props.options } : null);
const impact = computed(() => props.options ? effects.value : props.queuedEffects);
const notices = computed(() => (["agent", "focus"] as const).filter(key =>
  impact.value?.[key] === "same" || impact.value?.[key] === "format"));
const textures = computed(() => impact.value?.focus === "changed" ? impact.value.textures : []);
const active = computed(() => [props.agent, props.focus].some(v => v && v !== "None"));
const issueNames = computed(() => ({
  hands: t("scn_conflict_hands", "Bare or covered hands?"),
  gesture: t("scn_conflict_gesture", "Extended or curled fingers?"),
  view: t("scn_conflict_view", "Frontal or profile view?"),
  implant: t("scn_conflict_implant", "Implant edge beneath or on top of the skin?"),
  skin_garment: t("scn_conflict_skin_garment", "Mechanism in a skin opening or a clothing cutout?"),
}));
const skinLabels = computed<Record<string, string>>(() => ({
  edge: t("scn_map_edge", "Visible boundary"),
  overlay: t("scn_map_skin_overlay", "Hardware over skin"),
  recess: t("scn_map_skin_recess", "Hardware inside the opening"),
  attachments: t("scn_map_skin_attachments", "Fasteners, lights and markings"),
}));
function fieldName(field: string) {
  const [group, id, key] = field.split(".");
  if (group === "skin_hardware" && id) return skinLabels.value[id] ?? field;
  if (group === "elements" || group === "details") {
    const kind = detailFields.value.find(f => f.key === key)?.label ?? t("scn_map_observed", "Observation");
    return id + " · " + kind;
  }
  if (field === "crop") return t("scn_map_crop", "Crop");
  if (field === "frame+subject") return t("scn_map_subject", "Subject");
  return fields.value.find(f => f.key === field)?.label ?? field;
}

function change(event: Event, field: SceneField | DetailField, index?: number) {
  if (!saved.value) return;
  const next = structuredClone(saved.value);
  const text = (event.target as HTMLTextAreaElement).value;
  if (index === undefined) next.scene[field as SceneField] = text.trim() ? text : null;
  else next.scene.details[index]![field as DetailField] = text.trim() ? text : null;
  emit("change", JSON.stringify(next));
}

function changeTreatment(field: string, event?: Event) {
  if (!saved.value?.photographic_treatments?.[field]) return;
  const next = structuredClone(saved.value);
  const treatments = next.photographic_treatments!;
  const text = (event?.target as HTMLTextAreaElement | undefined)?.value.trim();
  if (text) treatments[field]!.rendering = text;
  else delete treatments[field];
  if (!Object.keys(treatments).length) delete next.photographic_treatments;
  emit("change", JSON.stringify(next));
}

function changeExtent(field:string,box:number[] | null,part?:string) {
  if (!saved.value?.positions?.[field]) return;
  const next=structuredClone(saved.value);
  const owner=next.positions![field]!;
  const target=part?owner.parts?.[part]:owner;
  if (!target) return;
  if (box) target.user_box=box;
  else delete target.user_box;
  emit("change",JSON.stringify(next));
}
</script>

<template>
  <div class="scene-map">
    <div class="scene-map-bar">
      <span role="status">{{ saved && !pending ? t("scn_map_queue_saved", "Queue uses the saved map.") : t("scn_map_queue_read", "Run Queue to read the image.") }}</span>
      <FilButton v-if="saved && pending" variant="sm" :label="t('scn_map_restore', 'Use previous map')" @click="emit('restore')" />
      <FilButton v-else-if="saved" variant="sm" :label="t('scn_map_reread', 'Read again')" @click="emit('read')" />
      <FilButton v-else-if="value && !pending" variant="sm" :label="t('scn_map_read', 'Read image')" @click="emit('read')" />
    </div>
    <div v-if="status !== 'idle'" class="map-check" aria-live="polite" :aria-busy="status === 'checking'">
      <span v-if="status === 'checking'">{{ t("scn_conflict_checking", "Checking descriptions…") }}</span>
      <button v-else-if="status === 'error'" type="button" class="map-retry" @click="retry++">
        {{ t("scn_conflict_retry", "Check unavailable · Retry") }}
      </button>
      <span v-else-if="!issues.length" class="map-clear"
        :title="t('scn_conflict_scope', 'Checks English descriptions of hands, finger pose, face angle, implant edges, and openings in skin or clothing.')">
        {{ t("scn_conflict_none", "No obvious conflicts in the scene map") }}
      </span>
      <section v-for="issue in issues" :key="issue.kind" class="map-issue">
        <div class="map-issue-title"><span aria-hidden="true">!</span>{{ issueNames[issue.kind] }}</div>
        <button v-for="source in issue.fields" :key="sourceKey(source) + source.quote" type="button"
          :title="t('scn_conflict_go', 'Edit this field')" @click="focusSource(editor, source)">
          <strong>{{ fieldName(source.field) }}{{ source.photo ? " · Raw Realism" : "" }}</strong>
          <span>{{ source.quote }}</span><i aria-hidden="true">›</i>
        </button>
      </section>
      <template v-if="status === 'ready' && active">
        <div v-if="!impact" class="map-hint">
          {{ options ? t('scn_effect_unavailable', 'Prompt comparison unavailable') : t('scn_effect_link', 'Linked input · Queue to compare') }}
        </div>
        <div v-else-if="notices.length || textures.length" class="map-effects">
          <span v-if="!options">{{ t('scn_effect_last', 'Last Queue') }}</span>
          <div v-for="key in notices" :key="key" class="map-effect" :data-effect="key"
            :title="t('scn_effect_hint', 'Compared with None for this setting only.')">
            <span>{{ key === 'agent' ? 'Agent' : 'Focus' }} · {{ props[key] }}</span>
            <b>{{ impact[key] === 'same' ? t('scn_effect_same', 'Same prompt as None') : t('scn_effect_format', 'Spacing only') }}</b>
          </div>
          <details v-if="textures.length" class="map-textures">
            <summary>{{ focus }}<b>{{ t('scn_effect_textures', 'Textures') }} · {{ textures.length }}</b></summary>
            <ul>
              <li v-for="item in textures" :key="item.field" :title="fieldName(item.field)">{{ item.quote }}</li>
            </ul>
          </details>
        </div>
      </template>
    </div>
    <details v-if="saved" ref="editor" class="scene-map-editor">
      <summary>{{ t("scn_map_edit_fields", "Map fields") }}</summary>
      <ScannerEvidenceFields v-if="saved.scene.schema_version === 3" :value="pending ? previous : value" :marked="marked"
        @change="emit('change', $event)" @select="selected = $event" />
      <template v-else>
      <label v-for="{ key, label } in fields" :key="key">
        {{ label }}
        <textarea :value="saved.scene[key] ?? ''" rows="2" spellcheck="false"
          :data-map-field="key" :class="{ 'map-warn': marked.has(key) }"
          @focus="selected = key === 'framing' || key === 'subject' ? 'framing+subject' : key"
          @change="change($event, key)" />
      </label>
      <details v-for="(detail, index) in saved.scene.details" :key="detail.id">
        <summary>{{ detail.id }}</summary>
        <label v-for="{ key, label } in detailFields" :key="key">
          {{ label }}
          <textarea :value="detail[key] ?? ''" rows="2" spellcheck="false"
            :data-map-field="'details.' + detail.id + '.' + key" :class="{ 'map-warn': marked.has('details.' + detail.id + '.' + key) }"
            @focus="selected = 'details.' + detail.id + '.' + key"
            @change="change($event, key, index)" />
        </label>
      </details>
      </template>
      <template v-for="(position,id) in saved.positions" :key="id">
      <ScannerExtent :name="String(id)"
        :box="position.box" :mirrored="position.mirrored_box" :override="position.user_box"
        :width="saved.scene.width ?? 1" :height="saved.scene.height ?? 1"
        @select="selected = 'positions.'+id" @save="changeExtent(String(id),$event)" />
      <ScannerExtent v-for="(bounds,part) in position.parts" :key="part" :name="id+' · '+part"
        :box="bounds.box" :mirrored="bounds.mirrored_box" :override="bounds.user_box"
        :width="saved.scene.width ?? 1" :height="saved.scene.height ?? 1"
        @select="selected = 'positions.'+id+'.parts.'+part" @save="changeExtent(String(id),$event,String(part))" />
      </template>
      <details v-for="(treatment, field) in saved.photographic_treatments" :key="field">
        <summary>{{ fieldName(String(field)) }} · Raw Realism</summary>
        <p>{{ treatment.basis }}</p>
        <label v-if="treatment.observation">{{ t("scn_map_treatment_source", "Applies to this observation") }} <textarea :value="treatment.observation" rows="2" readonly /></label>
        <label>{{ t("scn_map_treatment_render", "Photographic interpretation") }}
          <textarea :value="treatment.rendering" rows="2" :data-map-field="'photo:' + field"
            :class="{ 'map-warn': marked.has('photo:' + field) }" @focus="selected = String(field)" @change="changeTreatment(String(field), $event)" />
        </label>
        <button type="button" @click="changeTreatment(String(field))">{{ t("scn_map_treatment_clear", "Use observation only") }}</button>
      </details>
      <details v-if="fragments.length" class="scene-map-preview" open>
        <summary>Text</summary>
        <p v-for="(paragraph, index) in fragments" :key="index"><template
          v-for="(fragment, fragmentIndex) in paragraph"
          :key="fragment.field"><span v-if="fragmentIndex"> </span><span
            :class="{ 'scene-map-selected': selected === fragment.field, 'map-warn': marked.has(fragment.field) || marked.has('photo:' + fragment.field) }"
            :title="fragment.field">{{ fragment.text }}</span></template></p>
      </details>
      <p v-else-if="!pending">{{ t("scn_map_preview_pending", "Queue to rebuild Text and update the preview.") }}</p>
    </details>
  </div>
</template>

<style scoped>
.scene-map { min-width: 0; color: var(--fil-text); font: 12px/1.45 ui-sans-serif, system-ui, sans-serif; }
.scene-map-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px 8px; color: var(--fil-muted); }
.scene-map-editor { margin-top: 6px; padding: 0 8px; border: 1px solid var(--fil-border); border-radius: var(--fil-radius, 5px); max-height: min(44vh, 380px); overflow-y: auto; overscroll-behavior: contain; scroll-padding-top: 34px; }
.scene-map :deep(summary) { cursor: pointer; font-weight: 600; padding-block: 2px; }
.scene-map .scene-map-editor > summary { position: sticky; top: 0; z-index: 1; margin-inline: -8px; padding: 7px 8px; background: #17171d; color: #f1eff7; }
.scene-map :deep(label) { display: block; margin: 4px 0; color: var(--fil-muted); }
.scene-map :deep(:is(textarea, input, select)) { width: 100%; box-sizing: border-box; font: inherit; color: var(--fil-text); background: var(--fil-surface-1); border: 1px solid var(--fil-border); border-radius: var(--fil-radius, 5px); padding: 3px 6px; }
.scene-map :deep(textarea) { display: block; resize: vertical; }
.scene-map-editor :deep(button) { font: inherit; cursor: pointer; color: var(--fil-text); background: var(--fil-surface-1); border: 1px solid var(--fil-border); border-radius: var(--fil-radius, 5px); padding: 2px 6px; }
.scene-map-editor :deep(button:disabled) { opacity: .5; cursor: default; }
.scene-map :deep(:focus-visible) { outline: 1px solid var(--fil-accent); outline-offset: 1px; }
.scene-map-preview p { margin: 6px 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.scene-map-selected { outline: 1px solid currentColor; border-radius: 2px; }
.scene-map { --map-amber: #ffbf63; }
.map-check { margin: 5px 0; color: var(--fil-muted); }
.map-effects, .map-hint { margin-top: 5px; }
.map-effects { padding: 3px 8px; border-radius: 6px; background: #17181e; color: #e6e7ed; overflow-wrap: anywhere; }
.map-effect, .scene-map .map-textures > summary { display: flex; align-items: baseline; flex-wrap: wrap; gap: 2px 5px; padding: 3px 0; font-weight: 500; }
.map-effects b { margin-left: auto; font-weight: 500; color: #b9c9e0; }
.map-textures > summary::before { content: "▸"; }
.map-textures[open] > summary::before { content: "▾"; }
.map-textures b, .map-textures > summary::before, .map-textures li::marker { color: var(--fil-accent); }
.map-textures ul { margin: 2px 0 4px; padding-left: 16px; }
.map-textures li + li { margin-top: 3px; }
.map-clear::before { content: "✓"; margin-right: 6px; color: var(--fil-accent); }
.map-retry { background: transparent; font: inherit; color: var(--map-amber); border: 0; padding: 0; cursor: pointer; }
.map-issue { margin-top: 6px; border: 1px solid #ab763e; border-radius: 9px; background: #201a15; }
.map-issue-title { display: flex; gap: 7px; align-items: center; padding: 6px 9px; color: var(--map-amber); font-weight: 650; }
.map-issue-title span { flex: 0 0 15px; line-height: 15px; text-align: center; color: #201a15; background: var(--map-amber); border-radius: 50%; }
.map-issue button { display: grid; grid-template-columns: minmax(0, 1fr) 12px; gap: 1px 5px; width: 100%; padding: 5px 9px; text-align: left; cursor: pointer; font: inherit; color: #fbf1e4; border: 0; border-top: 1px solid #534133; background: transparent; white-space: normal; overflow-wrap: anywhere; }
.map-issue button:last-child { border-radius: 0 0 8px 8px; }
.map-issue button:hover, .map-issue button:focus-visible { background: #372b20; }
.map-issue strong { color: #e8b985; font-weight: 600; }
.map-issue i { grid-area: 1 / 2 / 3 / 3; align-self: center; color: var(--map-amber); font-size: 20px; font-style: normal; }
.scene-map :deep(details:has(> label > .map-warn) > summary) { color: var(--map-amber); }
.scene-map :deep(textarea.map-warn) { border-color: var(--map-amber); box-shadow: inset 2px 0 var(--map-amber); }
.scene-map :deep(textarea.map-warn:focus) { field-sizing: content; min-height: 3.5em; max-height: 12em; outline-color: var(--map-amber); }
.scene-map-editor:has(textarea.map-warn:focus)::after { content: ""; display: block; height: var(--map-reveal, 0); }
.scene-map :deep(textarea.map-warn::selection) { color: #211706; background: var(--map-amber); }
.scene-map-preview .map-warn { text-decoration: underline dotted var(--map-amber); text-underline-offset: 3px; }
</style>
