<script setup lang="ts">
import { computed, reactive } from "vue";
import { useI18n } from "@/composables/useI18n";
const { t } = useI18n();

type Surface = { name:string; cue:string };
type Element = { id: string; kind: string; appearance: string; material: Surface | null; additional_materials?: Surface[] };
type Overlap = { front: string; behind: string; boundary: string | null; parts?: {front: string; behind: string} };
type Field = "subject" | "crop" | "composition" | "background_color" | "source_medium" | "medium_evidence" | "pose" | "lighting";
type SkinField = "edge" | "overlay" | "recess" | "attachments";
type PortraitField = "head" | "gaze";
type EyeKey = "left_eye" | "right_eye";
type EyeState = "open" | "narrow" | "closed" | "covered" | "hidden";
type Eye = { state: EyeState; iris?: string | null; covering?: string | null };
type Evidence = { scene: Record<Field, string | null> & {
  width: number; height: number; elements: Element[]; overlaps: Overlap[];
  skin_hardware?: Partial<Record<SkinField, string | null>> | null;
  portrait?: (Partial<Record<PortraitField, string | null>> & Partial<Record<EyeKey, Eye | null>>) | null;
} };
const props = defineProps<{ value: string; marked: Set<string> }>();
const emit = defineEmits<{ change: [value: string]; select: [field: string] }>();
const saved = computed(() => JSON.parse(props.value) as Evidence);
const draft = reactive({ front: "", behind: "", boundary: "" });
const validOverlap = computed(() => {
  const ids = saved.value.scene.elements.map(el => el.id);
  return ids.includes(draft.front) && ids.includes(draft.behind) && draft.front !== draft.behind
    && Boolean(draft.boundary.trim()) && !saved.value.scene.overlaps.some(e => e.front === draft.front && e.behind === draft.behind);
});
const fields = computed<[Field, string][]>(() => [
  ["subject", t("scn_map_subject", "Subject")], ["crop", t("scn_map_crop", "Crop")], ["composition", t("scn_map_composition", "Composition")], ["background_color", t("scn_map_background_color", "Background color")], ["source_medium", t("scn_map_source_medium", "Source medium")],
  ["medium_evidence", t("scn_map_medium_evidence", "Medium cues")], ["pose", t("scn_map_pose", "Pose")], ["lighting", t("scn_map_lighting", "Lighting")],
]);
const skinFields = computed<[SkinField, string][]>(() => [
  ["edge", t("scn_map_edge", "Visible boundary")],
  ["overlay", t("scn_map_skin_overlay", "Hardware over skin")],
  ["recess", t("scn_map_skin_recess", "Hardware inside the opening")],
  ["attachments", t("scn_map_skin_attachments", "Fasteners, lights and markings")],
]);
const portraitFields = computed<[PortraitField, string][]>(() => [
  ["head", t("scn_map_head_orientation", "Head angle")],
  ["gaze", t("scn_map_gaze_direction", "Gaze direction")],
]);
const eyeFields = computed<[EyeKey, string][]>(() => [
  ["left_eye", t("scn_map_frame_left_eye", "Eye at frame left")],
  ["right_eye", t("scn_map_frame_right_eye", "Eye at frame right")],
]);
const eyeStates = computed<[EyeState, string][]>(() => [
  ["open", t("scn_map_eye_open", "Open")],
  ["narrow", t("scn_map_eye_narrow", "Slightly open")],
  ["closed", t("scn_map_eye_closed", "Closed eyelid")],
  ["covered", t("scn_map_eye_covered", "Covered")],
  ["hidden", t("scn_map_eye_hidden", "Out of view")],
]);
function edit(apply: (s: Evidence["scene"]) => void) {
  const data = structuredClone(saved.value);
  apply(data.scene);
  emit("change", JSON.stringify(data));
}
function input(event: Event) {
  return (event.target as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement).value.trim();
}
function showsIris(state: EyeState | undefined) {
  return state === "open" || state === "narrow";
}
function changeEyeState(event: Event, key: EyeKey) {
  const state = input(event) as EyeState | "";
  edit(s => {
    const portrait = (s.portrait ??= {});
    const eye = portrait[key];
    portrait[key] = state ? {
      state,
      iris: showsIris(state) ? eye?.iris ?? null : null,
      covering: state === "covered" ? eye?.covering ?? null : null,
    } : null;
  });
}
function changeEyeDetail(event: Event, key: EyeKey, field: "iris" | "covering") {
  const text = input(event) || null;
  edit(s => {
    const eye = s.portrait?.[key];
    if (eye) eye[field] = text;
  });
}
function changePart(event: Event, i: number, side: "front"|"behind") {
  const parts=saved.value.scene.overlaps[i]?.parts;
  if (!parts) return;
  const value=input(event);
  if (!value || value.toLowerCase()===parts[side==="front"?"behind":"front"].toLowerCase()) {
    (event.target as HTMLInputElement).value=parts[side];
    return;
  }
  edit(s=>{s.overlaps[i]!.parts![side]=value;});
}
function material(event: SubmitEvent, index: number, extraIndex?:number) {
  const values = new FormData(event.target as HTMLFormElement);
  const name = String(values.get("name") ?? "").trim();
  const cue = String(values.get("cue") ?? "").trim();
  if (name && cue) edit(s => {
    const element=s.elements[index]!;
    if(extraIndex===undefined) element.material={name,cue};
    else element.additional_materials![extraIndex]={name,cue};
  });
}
function addOverlap() {
  if (!validOverlap.value) return;
  edit(s => { s.overlaps.push({ ...draft, boundary: draft.boundary.trim() }); });
  Object.assign(draft, { front: "", behind: "", boundary: "" });
}
</script>
<template>
  <p>{{ saved.scene.width }} × {{ saved.scene.height }} px</p>
  <label v-for="[key, label] in fields" :key="key">{{ label }}
    <textarea :value="saved.scene[key] ?? ''" @focus="emit('select', key === 'subject' ? 'frame+subject' : key)"
      :data-map-field="key === 'subject' ? 'frame+subject' : key"
      :class="{ 'map-warn': marked.has(key === 'subject' ? 'frame+subject' : key) }"
      @change="edit(s => { s[key] = input($event) || null; })" />
  </label>
  <details class="evidence-group">
    <summary>{{ t("scn_map_skin_hardware", "Skin and hardware") }}</summary>
    <p class="evidence-hint">{{ t("scn_map_english_sentences", "Describe each visible detail in a full English sentence.") }}</p>
    <label v-for="[key, label] in skinFields" :key="key">{{ label }}
      <textarea :value="saved.scene.skin_hardware?.[key] ?? ''" rows="2" lang="en" spellcheck="false"
        :data-map-field="'skin_hardware.' + key" :class="{ 'map-warn': marked.has('skin_hardware.' + key) }"
        @focus="emit('select', 'skin_hardware.' + key)"
        @change="edit(s => { (s.skin_hardware ??= {})[key] = input($event) || null; })" />
    </label>
  </details>
  <details class="evidence-group">
    <summary>{{ t("scn_map_portrait_features", "Face and eyes") }}</summary>
    <p class="evidence-hint">{{ t("scn_map_english_sentences", "Describe each visible detail in a full English sentence.") }}</p>
    <label v-for="[key, label] in portraitFields" :key="key">{{ label }}
      <textarea :value="saved.scene.portrait?.[key] ?? ''" rows="2" lang="en" spellcheck="false"
        :data-map-field="'portrait.' + key" :class="{ 'map-warn': marked.has('portrait.' + key) }"
        @focus="emit('select', 'portrait.' + key)"
        @change="edit(s => { (s.portrait ??= {})[key] = input($event) || null; })" />
    </label>
    <div class="eye-fields">
      <fieldset v-for="[key, label] in eyeFields" :key="key">
        <legend>{{ label }}</legend>
        <label>{{ t("scn_map_eye_state", "State") }}
          <select :value="saved.scene.portrait?.[key]?.state ?? ''" :data-map-field="'portrait.' + key"
            :class="{ 'map-warn': marked.has('portrait.' + key) }"
            @focus="emit('select', 'portrait.' + key)" @change="changeEyeState($event, key)">
            <option value="">{{ t("scn_map_eye_unspecified", "Unspecified") }}</option>
            <option v-for="[state, stateLabel] in eyeStates" :key="state" :value="state">{{ stateLabel }}</option>
          </select>
        </label>
        <label v-if="showsIris(saved.scene.portrait?.[key]?.state)">{{ t("scn_map_eye_iris", "Iris color (English)") }}
          <input :value="saved.scene.portrait?.[key]?.iris ?? ''" placeholder="olive green" lang="en" spellcheck="false"
            @focus="emit('select', 'portrait.' + key)" @change="changeEyeDetail($event, key, 'iris')" />
        </label>
        <label v-if="saved.scene.portrait?.[key]?.state === 'covered'">{{ t("scn_map_eye_covering", "Covering object (English)") }}
          <input :value="saved.scene.portrait?.[key]?.covering ?? ''" placeholder="a dark plate" lang="en" spellcheck="false"
            @focus="emit('select', 'portrait.' + key)" @change="changeEyeDetail($event, key, 'covering')" />
        </label>
      </fieldset>
    </div>
  </details>
  <details v-for="(el, i) in saved.scene.elements" :key="el.id">
    <summary>{{ el.id }} · {{ el.kind }}</summary>
    <label>{{ t("scn_map_observed", "Observation") }}<textarea :value="el.appearance" @focus="emit('select','elements.' + el.id + '.appearance')"
      :data-map-field="'elements.' + el.id + '.appearance'" :class="{ 'map-warn': marked.has('elements.' + el.id + '.appearance') }"
      @change="edit(s => { s.elements[i]!.appearance = input($event); })" /></label>
    <form @submit.prevent="material($event, i)">
      <label>{{ t("scn_map_material", "Material") }}<input name="name" :value="el.material?.name ?? ''" required
        @focus="emit('select','elements.' + el.id + '.material.name')" /></label>
      <label>{{ t("scn_map_material_cue", "Visible material cue") }}<input name="cue" :value="el.material?.cue ?? ''" required
        @focus="emit('select','elements.' + el.id + '.material.cue')" /></label>
      <button type="submit">{{ t("scn_map_material_save", "Save material") }}</button>
      <button v-if="el.material" type="button" @click="edit(s => { s.elements[i]!.material = null; })">{{ t("scn_map_material_clear", "Clear material") }}</button>
    </form>
    <form v-for="(surface,j) in el.additional_materials" :key="j" @submit.prevent="material($event,i,j)">
      <label>{{ t("scn_map_material", "Material") }}<input name="name" :value="surface.name" required @focus="emit('select','elements.'+el.id+'.additional_materials.'+j+'.name')" /></label>
      <label>{{ t("scn_map_material_cue", "Visible material cue") }}<input name="cue" :value="surface.cue" required @focus="emit('select','elements.'+el.id+'.additional_materials.'+j+'.cue')" /></label>
      <button type="submit">{{ t("scn_map_material_save", "Save material") }}</button>
      <button type="button" @click="edit(s=>{s.elements[i]!.additional_materials!.splice(j,1)})">{{ t("scn_map_material_clear", "Clear material") }}</button>
    </form>
  </details>
  <div v-for="(edge, i) in saved.scene.overlaps" :key="edge.front+'-'+edge.behind">
    <template v-if="edge.parts">
      <label v-for="side in (['front','behind'] as const)" :key="side">{{ side === 'front' ? t('scn_map_front', 'In front') : t('scn_map_behind', 'Behind') }} · {{ edge[side] }}
        <input :value="edge.parts[side]" required @focus="emit('select','overlap.' + edge.front + '.' + edge.behind)"
          @change="changePart($event,i,side)" />
      </label>
    </template>
    <label>{{ edge.front }} → {{ edge.behind }}
    <textarea :value="edge.boundary" @focus="emit('select','overlap.' + edge.front + '.' + edge.behind)"
      @change="edit(s => { s.overlaps[i]!.boundary = input($event) || null; })" />
    </label>
    <button type="button" @click="edit(s => { s.overlaps.splice(i, 1); })">{{ t("scn_map_remove_overlap", "Remove overlap") }}</button>
  </div>
  <details v-if="saved.scene.elements.length > 1">
    <summary>{{ t("scn_map_add_overlap", "Add overlap") }}</summary>
    <form @submit.prevent="addOverlap">
      <label>{{ t("scn_map_front", "In front") }}<select v-model="draft.front"><option disabled value=""></option><option v-for="el in saved.scene.elements" :key="el.id">{{ el.id }}</option></select></label>
      <label>{{ t("scn_map_behind", "Behind") }}<select v-model="draft.behind"><option disabled value=""></option><option v-for="el in saved.scene.elements" :key="el.id">{{ el.id }}</option></select></label>
      <label>{{ t("scn_map_edge", "Visible boundary") }}<textarea v-model="draft.boundary" /></label>
      <button type="submit" :disabled="!validOverlap">{{ t("scn_map_save_overlap", "Save overlap") }}</button>
    </form>
  </details>
</template>

<style scoped>
.evidence-group {
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-radius, 5px);
  margin: 6px 0;
  padding: 3px 6px;
}
.evidence-group:has(.map-warn) > summary { color: var(--map-amber); }
.evidence-hint { color: var(--fil-muted); margin: 2px 0 5px; }
.eye-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));
  gap: 6px;
  margin: 6px 0 3px;
}
.eye-fields fieldset {
  min-width: 0;
  margin: 0;
  padding: 0 6px 3px;
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-radius, 5px);
}
.eye-fields select.map-warn {
  border-color: var(--map-amber);
  box-shadow: inset 2px 0 var(--map-amber);
}
</style>
