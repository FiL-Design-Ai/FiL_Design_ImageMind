<script setup lang="ts">
/** FiLOpticScanner — image analysis / prompt expansion via LLM. */
import { computed, ref, watch } from "vue";
import {
  FilChipGrid, FilChipList, FilSegmented, FilSection, FilButton,
  FilSelect, FilSlider, FilTextArea, FilSeedRow, FilToggle,
} from "@/components/widgets";
import StyleBrowser, { type StyleSource } from "@/components/nodes/StyleBrowser.vue";
import ScannerSceneMap from "@/components/widgets/opticScanner/ScannerSceneMap.vue";
import type { SceneEffects, SceneOptions } from "@/components/widgets/opticScanner/useSceneConflicts";
import { toast } from "@/stores/toastStore";
import { NODE_CONTRACTS, type WidgetSpec } from "@/api/contracts";
import type { ScannerState } from "@/nodes2/nodes/scanner";
import { useI18n } from "@/composables/useI18n";
import { usePanelText } from "@/composables/usePanelText";
import { clampSeed, findFilWidget, randomSeed } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";

const props = defineProps<{ state: ScannerState }>();
const { t, state: panelLocale } = useI18n();
const tr = usePanelText();

const creativeLabels = computed<Record<string, string>>(() => ({
  Auto: t("scn_creative_auto", "Auto"),
  Exact: t("scn_creative_exact", "Exact"),
  Develop: t("scn_creative_develop", "Develop"),
  Reimagine: t("scn_creative_reimagine", "Reimagine"),
}));
const creativeTooltips = computed<Record<string, string>>(() => ({
  Auto: t("tt_creative_freedom", "Choose how much the prompt may add. Auto uses Exact for an image or saved map and Develop for a text idea. Switching levels does not reread a saved map."),
  Exact: t("scn_creative_exact_tt", "Use visible or stated details. Avoid inventing objects and actions."),
  Develop: t("scn_creative_develop_tt", "Fill in unspecified visual details while keeping the scene and your instructions. A saved map adds subtle emphasis to depth or texture."),
  Reimagine: t("scn_creative_reimagine_tt", "Try a bolder visual treatment while keeping the subject and your explicit instructions. A saved map emphasizes contrast."),
}));
const creativeFreedom = computed(() => String(getValue("creative_freedom", "Auto")));

const warningLabels = computed<Record<string, string>>(() => ({
  lettering: t("scn_prompt_check_lettering", "Missing exact lettering"),
  count: t("scn_prompt_check_count", "Check the count"),
  direction: t("scn_prompt_check_direction", "Check the direction"),
  background: t("scn_prompt_check_background", "Check the background color"),
  command: t("scn_prompt_check_command", "Possible editing command"),
  conflict: t("scn_prompt_check_conflict", "Conflicting descriptions"),
  truncated: t("scn_prompt_check_truncated", "The model’s reply was cut short"),
  unresolved_edit: t("scn_prompt_check_unresolved_edit", "Edit the map manually and remove this command"),
  missing_change: t("scn_prompt_check_missing_change", "Check the requested change"),
}));

const contract = NODE_CONTRACTS["FiLOpticScanner"];
const widgets: WidgetSpec[] = [
  ...(contract?.inputs.required ?? []),
  ...(contract?.inputs.optional ?? [])
];

// FilSection applies `text-transform: uppercase` itself, so these fallbacks
// stay in normal case — the header still renders uppercase.
const SECTION_LABEL_KEYS: Record<string, [string, string]> = {
  prompt: ["scn_section_prompt", "📝 Prompt/Text"],
  custom: ["scn_section_custom", "✨ Custom Style"],
  agent: ["scn_section_agent", "🕵️ Agent & Model"],
  output: ["scn_section_output", "📤 Output"],
  advanced: ["scn_section_advanced", "🎨 Style"],
  actions: ["scn_section_actions", "⚡ Actions"],
};

// These fields stay as native LiteGraph widgets (not hidden in scanner.ts)
// so ComfyUI's drag-to-connect works on them. They are excluded from the
// Vue panel to avoid a duplicate — the native widget renders above the panel.

function sectionLabel(section: string): string {
  const entry = SECTION_LABEL_KEYS[section];
  return entry ? t(entry[0], entry[1]) : section.toUpperCase();
}

const WIDGET_TOOLTIP_KEYS: Record<string, string> = {
  config: "tt_config",
  agent: "tt_agent",
  agent_focus: "tt_agent_focus",
  image: "tt_image",
  prompt: "tt_prompt",
  negative_prompt: "tt_neg_prompt",
  detail_level: "tt_detail",
  creative_freedom: "tt_creative_freedom",
  language: "tt_lang",
  model_type: "tt_model_type",
  prompt_mode: "tt_prompt_mode",
  photo_style: "tt_photo_style",
  nsfw_photo_style: "tt_nsfw_photo_style",
  art_style: "tt_art_style",
  nsfw_art_style: "tt_nsfw_art_style",
  custom_style: "tt_custom_style",
  temperature: "tt_temperature",
  seed: "tt_provider_seed",
  max_tokens: "tt_max_tokens",
  response_format: "tt_response_format",
  video_duration: "tt_video_duration",
  video_aspect: "tt_video_aspect",
  video_sound: "tt_video_sound",
  video_camera: "tt_video_camera",
};

function widgetTooltip(w: WidgetSpec): string {
  const key = WIDGET_TOOLTIP_KEYS[w.name];
  return key ? t(key, w.tooltip || "") : w.tooltip || "";
}

const FIELD_EMOJIS: Record<string, string> = {
  prompt: "✍️",
  negative_prompt: "🚫",
  custom_style: "✨",
  response_format: "📋",
  agent: "🕵️",
  agent_focus: "🎯",
  model_type: "🧠",
  detail_level: "🔍",
  language: "🌐",
  prompt_mode: "⚙️",
  max_image_side: "📏",
  photo_style: "📷",
  nsfw_photo_style: "🔞",
  art_style: "🎨",
  nsfw_art_style: "🔞",
  temperature: "🌡️",
  seed: "🌱",
  max_tokens: "📊",
  image: "🖼️",
  video_duration: "⏱",
  video_aspect: "📐",
  video_sound: "🔊",
  video_camera: "🎥",
};

/**
 * Shorter names for the three grids that share the Agent block: under a header
 * already reading "AGENT & MODEL", "Agent Focus" and "Model Type" repeat it.
 */
const fieldNames: Record<string, [string, string]> = {
  prompt: ["Prompt", "Промпт"],
  negative_prompt: ["Negative prompt", "Негативный промпт"],
  custom_style: ["Custom style", "Свой стиль"],
  response_format: ["Response Format", "Формат ответа"],
  agent: ["Agent", "Агент"],
  agent_focus: ["Focus", "Акцент"],
  model_type: ["Model", "Модель"],
  language: ["Language", "Язык"],
  prompt_mode: ["Prompt Mode", "Режим промпта"],
  video_duration: ["Video Duration", "Длительность видео"],
  video_aspect: ["Video Aspect", "Пропорции кадра"],
  video_sound: ["Video Sound", "Звук видео"],
  video_camera: ["Video Camera", "Движение камеры"],
};

function formatFieldLabel(w: WidgetSpec): string {
  if (w.name === "creative_freedom") return "✨ " + t("scn_creative_freedom", "Creative freedom");
  if (w.name === "detail_level") return "🔍 " + t("scn_detail_level", "Detail level");
  if (w.label) return w.label;
  const emoji = FIELD_EMOJIS[w.name] || "";
  const known = fieldNames[w.name];
  const base = known ? tr(...known) : w.name
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
  return emoji ? `${emoji} ${base}` : base;
}

// ── Text fields that double as input sockets ─────────────────────────────
// Each of these has a hidden native widget behind it, and hiding a widget hides
// its input socket too — nodes2/scanner.ts puts the sockets back, and the dots
// are lined up with the fields here so it is obvious which one feeds which.
// While a link is attached the field is read-only: anything typed into it would
// be silently overridden by the link when the prompt is queued.
const SOCKET_FIELD_NAMES = ["prompt", "negative_prompt", "custom_style"];
/** Fields that absorb the height the user drags past the panel's content. */
const GROWABLE_FIELD_NAMES = new Set(["prompt", "negative_prompt"]);

function isSocketField(name: string): boolean {
  return SOCKET_FIELD_NAMES.includes(name);
}
function isGrowable(name: string): boolean {
  return GROWABLE_FIELD_NAMES.has(name);
}

// The socket dots have to follow the fields: they move whenever a section is
// collapsed, the node is resized, or the panel is stretched. This node used to
// re-measure them on a 300ms interval that ran for as long as the node existed
// — three scanners on a canvas meant ten DOM measurement passes a second with
// nothing on screen moving. `useWidgetSockets` is the event-driven version of
// the same job (a ResizeObserver and a MutationObserver on the panel, plus the
// `linkVersion` counter for a wire being connected, which no DOM change
// accompanies); it was extracted FROM this component and every other panel had
// already moved over. The counter only arrives because scanner.ts installs
// `installWidgetSocketSync` — without that, connecting a wire would leave the
// field looking editable.
const { setFieldEl, isLinked } = useWidgetSockets(props.state, [...SOCKET_FIELD_NAMES, "seed"]);

function fieldTooltip(w: WidgetSpec): string {
  if (isLinked(w.name)) return t("scn_field_linked_tt", "Driven by the connected input — disconnect it to type here.");
  return widgetTooltip(w);
}

const isUnifiedStylePickerOpen = ref<boolean>(false);

function parseDisplayStyles(value: string): string[] {
  if (!value || value === "None") return [];
  const parts = value.split("|").map((s) => s.trim()).filter((s) => s && s !== "None");
  return parts.map((part) => {
    const idx = part.indexOf("/");
    const sub = idx === -1 ? part : part.slice(idx + 1);
    return sub.replace(/^[\p{Emoji_Presentation}\p{Extended_Pictographic}\s]+/gu, "").trim();
  });
}

const activeStylesSummary = computed(() => {
  const active: string[] = [];
  const ps = parseDisplayStyles(String(getValue("photo_style", "None")));
  const nps = parseDisplayStyles(String(getValue("nsfw_photo_style", "None")));
  const as = parseDisplayStyles(String(getValue("art_style", "None")));
  const nas = parseDisplayStyles(String(getValue("nsfw_art_style", "None")));

  for (const s of ps) active.push(`📷 ${s}`);
  for (const s of nps) active.push(`🔞 ${s}`);
  for (const s of as) active.push(`🎨 ${s}`);
  for (const s of nas) active.push(`🔞 ${s}`);

  if (active.length === 0) return t("scn_style_button_none", "🎨 Style: None");
  return active.join(" | ");
});

const activeStylesCount = computed(() => {
  const ps = parseDisplayStyles(String(getValue("photo_style", "None")));
  const nps = parseDisplayStyles(String(getValue("nsfw_photo_style", "None")));
  const as = parseDisplayStyles(String(getValue("art_style", "None")));
  const nas = parseDisplayStyles(String(getValue("nsfw_art_style", "None")));
  return ps.length + nps.length + as.length + nas.length;
});

const styleTabs = [
  { id: "photo_style", icon: "📷", labelKey: "scn_style_photo_label", fallback: "Photo" },
  { id: "nsfw_photo_style", icon: "🔞", labelKey: "scn_style_nsfw_photo_label", fallback: "NSFW Photo" },
  { id: "art_style", icon: "🎨", labelKey: "scn_style_art_label", fallback: "Art" },
  { id: "nsfw_art_style", icon: "🔞", labelKey: "scn_style_nsfw_art_label", fallback: "NSFW Art" },
];

function getStyleValue(name: string): string {
  return String(getValue(name, "None") || "None");
}
function getStyleOptions(name: string): string[] {
  const w = widgets.find((x) => x.name === name);
  return w?.values || [];
}

/**
 * The four lists, handed to the browser as one pool.
 *
 * The four tabs the picker used to have are rows in its left column now, so a
 * search finds a style whichever list it lives in — which is the whole reason
 * this stopped being four separate pickers. What gets STORED is unchanged: one
 * `"None"`-or-`"a | b"` string per widget, exactly as before.
 */
const styleSources = computed<StyleSource[]>(() =>
  styleTabs.map((tab) => ({
    id: tab.id,
    label: t(tab.labelKey, tab.fallback),
    icon: tab.icon,
    options: getStyleOptions(tab.id),
    value: getStyleValue(tab.id),
  })),
);

function clearAllStyles() {
  setValue("photo_style", "None");
  setValue("nsfw_photo_style", "None");
  setValue("art_style", "None");
  setValue("nsfw_art_style", "None");
}

// ── How the contract's sections become the panel's blocks ────────────────
//
// The contract names one section per *axis* (agent, focus, model), which is
// what it is for — it describes the fields, not the panel. Drawn one header
// each, those three cost five rows of chrome before a single chip, on a node
// whose actual job is the prompt at the top. They are one block here, with the
// per-field labels below telling the grids apart (which is why `agent_focus`
// got its own section in registry.py in the first place — the labels are what
// pays that comment off).
//
// `custom_style` moves the other way: it is a prompt field by contract, but
// it is edited far less often than the two above it, so it gets a collapsible
// block of its own rather than a permanent 48px.
const SECTION_MERGE: Record<string, string> = { focus: "agent", model: "agent" };
const WIDGET_SECTION: Record<string, string> = { custom_style: "custom", response_format: "format" };
/** Draw order. A section not listed here follows in contract order. */
const SECTION_ORDER = ["prompt", "custom", "agent", "output", "format"];

function sectionOf(w: WidgetSpec): string {
  const named = WIDGET_SECTION[w.name];
  if (named) return named;
  const section = (w.section as string) || "_";
  return SECTION_MERGE[section] ?? section;
}

const grouped = computed(() => {
  const map: Record<string, WidgetSpec[]> = {};
  for (const w of widgets) {
    if (w.section === "scene-map") continue;
    const fields = map[sectionOf(w)] ??= [];
    // Serialized last for compatibility, displayed alongside Detail.
    if (w.name === "creative_freedom") fields.splice(fields.findIndex(f => f.name === "detail_level") + 1, 0, w);
    else fields.push(w);
  }
  const ordered: Record<string, WidgetSpec[]> = {};
  for (const key of SECTION_ORDER) if (map[key]) ordered[key] = map[key];
  for (const key of Object.keys(map)) if (!(key in ordered)) ordered[key] = map[key];
  return ordered;
});

/** Sections whose header carries a readout of what is selected inside. */
const SECTION_SUMMARY_FIELDS: Record<string, string[]> = {
  agent: ["agent", "agent_focus", "model_type"],
  output: ["detail_level", "creative_freedom", "language", "prompt_mode"],
};

/** `"⚪ None"` → `"None"`: the chips carry emojis, a one-line readout can't. */
function stripLeadingEmoji(value: string): string {
  return value.replace(/^[\p{Emoji_Presentation}\p{Extended_Pictographic}️\s]+/gu, "").trim();
}

const scannerOptionRu = new Map(Object.entries({
  None: "Нет",
  "Raw Realism": "Чистый реализм",
  Portrait: "Портрет",
  Products: "Предметная съёмка",
  "Nature & Landscape": "Природа и пейзаж",
  "Art & Illustration": "Искусство и иллюстрация",
  Fashion: "Мода",
  Animals: "Животные",
  Architecture: "Архитектура",
  Interior: "Интерьер",
  City: "Город",
  Transport: "Транспорт",
  Food: "Еда",
  Games: "Игры",
  "Hardcore 18+": "Откровенный 18+",
  "Perfect Imperfections": "Естественные несовершенства",
  Composition: "Композиция",
  "Lighting & Color": "Свет и цвет",
  "Ultra Detail": "Сверхдетализация",
  Cinematic: "Кинематографично",
  "Emotion & Motion": "Эмоции и движение",
  "Auto/None": "Авто / нет",
  Auto: "Авто",
  Video: "Видео",
  "Prose (DiT)": "Проза (DiT)",
  "Timeline (H3)": "Таймлайн (H3)",
  text: "Текст",
  tags: "Теги",
  json: "JSON",
  tiny: "Минимум",
  short: "Кратко",
  normal: "Обычно",
  detailed: "Подробно",
  ultra: "Максимум",
  en: "Английский",
  ru: "Русский",
  Hybrid: "Гибридный",
  "Two-Stage": "Двухэтапный",
  Off: "Выкл.",
  Layered: "Многослойный",
  "Locked-off": "Неподвижная камера",
  "Dolly in": "Наезд",
  "Dolly out": "Отъезд",
  Orbit: "Облёт",
  Pan: "Панорама",
  "Handheld follow": "Слежение с рук",
  "Crane up": "Подъём камеры",
  "FPV push": "Пролёт FPV",
  "Rack focus": "Перевод фокуса",
}));

function optionLabel(value: string): string {
  const name = stripLeadingEmoji(value);
  const ru = scannerOptionRu.get(name);
  return ru ? tr(value, value.replace(name, ru)) : value;
}

function optionLabels(values?: string[] | null): Record<string, string> {
  return Object.fromEntries((values ?? []).map(value => [value, optionLabel(value)]));
}

/**
 * What a collapsed section is currently set to, e.g. `None · None · Auto/None`.
 * Only rendered while collapsed — open, the fields say it themselves.
 */
function sectionSummary(section: string): string {
  if (!isCollapsed(section)) return "";
  const fields = SECTION_SUMMARY_FIELDS[section];
  if (!fields) return "";
  return fields
    .map((name) => {
      const spec = widgets.find((w) => w.name === name);
      if (spec && !isWidgetVisible(spec)) return "";
      if (name === "creative_freedom") return creativeFreedom.value === "Auto" ? "" : creativeLabels.value[creativeFreedom.value];
      const fallback = spec?.default != null ? String(spec.default) : "";
      return stripLeadingEmoji(optionLabel(String(getValue(name, fallback))));
    })
    .filter((part) => part)
    .join(" · ");
}



function getValue(name: string, fallback: unknown = ""): unknown {
  return props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback;
}
function setValue(name: string, v: unknown) { props.state.nodeState[name] = v; }

type ScenePreview = { scene_map: string; scene_agent: string; scene_focus: string; creative_freedom?: string; scene_fragments: {field: string; text: string}[][]; scene_effects?: SceneEffects };
const sceneMode = computed(() => getValue("scene_map_enabled") === true);
const sceneValue = computed(() => String(getValue("scene_map")));
const scenePrevious = computed(() => String(props.state.ui.sceneMapBeforeRead ?? ""));
const sceneAgent = computed(() => stripLeadingEmoji(String(getValue("agent"))));
const sceneFocus = computed(() => stripLeadingEmoji(String(getValue("agent_focus"))));
const scenePreview = computed(() => {
  const preview = props.state.ui.sceneMapPreview as ScenePreview | undefined;
  return preview?.scene_map === sceneValue.value && preview.scene_agent === sceneAgent.value &&
    preview.scene_focus === sceneFocus.value && (preview.creative_freedom ?? "Auto") === creativeFreedom.value
    ? preview : undefined;
});
const sceneOptions = computed<SceneOptions | undefined>(() => {
  // A linked input's queued value can differ from the hidden widget.
  if ([...SOCKET_FIELD_NAMES, "seed"].some(isLinked)) return undefined;
  const options: SceneOptions = { seed: seedValue.value, creative_freedom: creativeFreedom.value };
  for (const name of ["model_type", "response_format", "detail_level", "photo_style", "art_style",
    "nsfw_photo_style", "nsfw_art_style", ...SOCKET_FIELD_NAMES]) {
    options[name] = String(getValue(name));
  }
  return options;
});
function readSceneMap() {
  if (sceneValue.value && !sceneValue.value.startsWith("read:")) props.state.ui.sceneMapBeforeRead = sceneValue.value;
  setValue("scene_map", "read:v3:" + crypto.randomUUID());
}

// Contract-driven visibility: a widget with `visible_when` renders only while
// the named widget's value matches (`visible_when_value` may be a list). The
// video shot parameters use it to appear solely for the Video / MiniMax H3
// model types; hidden values stay in nodeState, so switching back restores
// them. The backend applies the same gate before injecting anything, so a
// hidden value can never leak into a non-video run.
function isWidgetVisible(w: WidgetSpec): boolean {
  if (w.name === "prompt_mode" && sceneMode.value) return false;
  if (!w.visible_when) return true;
  const current = getValue(w.visible_when, "");
  const expected = w.visible_when_value;
  if (Array.isArray(expected)) return expected.includes(current);
  return current === expected;
}

// Duration slider bounds follow the active video profile. Mirrors
// VIDEO_DURATION_RANGES in common/data.py (single source of truth there;
// the backend clamps again at injection time, so a stale value here can
// never produce an invalid prompt).
const VIDEO_DURATION_RANGES: Record<string, [number, number]> = {
  "Video": [2, 20],
  "MiniMax H3": [4, 15],
  "Timeline (H3)": [4, 15],
};
function videoDurationBounds(): { min: number; max: number } {
  const range = VIDEO_DURATION_RANGES[String(getValue("model_type", "Auto/None"))];
  const [min, max] = range ?? [0, 20];
  return { min, max };
}
watch(() => String(getValue("model_type", "Auto/None")), () => {
  const value = Number(getValue("video_duration", 0)) || 0;
  if (value <= 0) return;
  const { min, max } = videoDurationBounds();
  setValue("video_duration", Math.max(min, Math.min(max, value)));
});

// Section collapse state lives in `state.ui` (the UI-only bucket documented
// in FilNodeState) so it survives workflow save/load like everything else
// here. Previously FilSection was passed a hardcoded `model-value="false"`
// with no listener — the arrow looked clickable but toggling it did nothing.
//
// Custom Style/Agent/Output/Styles start collapsed on a fresh node (before the
// user has ever toggled them) so the panel isn't cluttered on first drop; once
// a value is explicitly stored in `state.ui` it always wins over this default.
// A workflow saved before `focus`/`model` merged into `agent` still carries
// `collapsed_focus`/`collapsed_model` in `state.ui`; nothing reads them now,
// and they cost a few bytes rather than a migration.
const DEFAULT_COLLAPSED = new Set(["custom", "agent", "output", "advanced"]);

function isCollapsed(section: string): boolean {
  const stored = (props.state.ui as Record<string, unknown>)[`collapsed_${section}`];
  if (stored === undefined) return DEFAULT_COLLAPSED.has(section);
  return Boolean(stored);
}
function setCollapsed(section: string, collapsed: boolean) {
  (props.state.ui as Record<string, unknown>)[`collapsed_${section}`] = collapsed;
}

// Restore on workflow load — already covered (state is reactive).
watch(() => props.state.nodeState, () => {}, { deep: true });

// Bottom seed block — mirrors FiLSeed/Seed.vue's own mechanism (mode +
// readout + Use last/New fixed). `scanner.ts` hides both native seed/
// control_after_generate widgets; randomization is driven by ComfyUI
// core's native `control_after_generate` on the hidden seed widget
// (verified: core randomizes it each queue even while hidden) — the
// graphToPrompt hook this used to rely on doesn't fire on queue in this
// frontend version, so it never actually injected anything.
const seedMode = computed({
  get: () => (props.state.nodeState.seed_mode as "random" | "fixed") ?? "random",
  set: (v) => { props.state.nodeState.seed_mode = v; },
});
/** The node's own seed widget — the range a fixed seed has to fit into. */
function seedWidget() {
  return props.state.node ? findFilWidget(props.state.node, "seed") : undefined;
}
const seedValue = computed({
  // `Number(x) || -1` turned a pinned seed of 0 into -1, which on this node
  // means "let the provider pick one" — the one value that unpins it.
  get: () => {
    const raw = Number(props.state.nodeState.seed ?? -1);
    return Number.isFinite(raw) ? raw : -1;
  },
  // Belt and braces — see the same note in HiResFix.vue. The claim that the
  // createSyncedNodeState mirror cannot reach the seed widget was measured
  // false against a live ComfyUI 1.47.10 on 2026-08-02; the direct write stays
  // because a fixed seed that silently fails to queue is expensive, not because
  // the mirror is broken.
  set: (v) => {
    const w = seedWidget();
    const value = clampSeed(v, w);
    props.state.nodeState.seed = value;
    if (w) w.value = value;
  },
});
const seedDisplay = computed(() => (seedMode.value === "fixed" ? `${seedValue.value}` : panelLocale.lang === "ru" ? "Случайно" : "random"));

// Point core's seed control at the mode the panel wants: "fixed" pins the
// widget so re-queuing a fixed seed doesn't drift and the LLM-call cache
// (fingerprint_inputs) stays warm; "randomize" makes core draw a fresh
// seed into the hidden widget every queue.
watch(seedMode, (mode) => {
  const node = props.state.node;
  const ctrl = node ? findFilWidget(node, "control_after_generate") : null;
  if (ctrl) ctrl.value = mode === "fixed" ? "fixed" : "randomize";
}, { immediate: true });

function setRandomSeed() {
  // Core draws the next value *after* queueing. Don't send the previous
  // fixed value on the first random run.
  seedValue.value = Math.max(0, randomSeed(seedWidget()));
  seedMode.value = "random";
}
function useLastSeed() {
  const last = props.state.lastRunSeed;
  if (last == null || !Number.isSafeInteger(last) || last < 0) {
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

</script>

<template>
  <div class="fil-scanner-root">
    <aside v-if="state.promptWarnings?.length" class="prompt-check" role="status">
      <strong>{{ t("scn_prompt_check_title", "Check the last prompt") }}</strong>
      <ul>
        <li v-for="(issue, i) in state.promptWarnings" :key="i">
          <span>{{ t("scn_prompt_check_frame", "Frame") }} {{ issue.frame }} · {{ warningLabels[issue.code] ?? issue.code }}</span>
          <div v-if="issue.detail" dir="auto">{{ issue.detail }}</div>
        </li>
      </ul>
    </aside>
    <FilToggle :model-value="sceneMode ? 'ON' : 'OFF'" :label="t('scn_scene_map_toggle', 'Scene Map')"
      :title="t('scn_map_settings', 'Read in English with Gemini from Provider Loader or with a connected local vision CLIP.')"
      @update:model-value="setValue('scene_map_enabled', $event === 'ON')" />
    <ScannerSceneMap v-if="sceneMode" :value="sceneValue" :previous="scenePrevious" :fragments="scenePreview?.scene_fragments ?? []"
      :agent="sceneAgent" :focus="sceneFocus" :options="sceneOptions" :queued-effects="scenePreview?.scene_effects"
      @change="setValue('scene_map', $event)" @read="readSceneMap" @restore="setValue('scene_map', scenePrevious)" />
    <template v-for="(specs, section) in grouped" :key="section">
      <div v-if="section !== 'styles'" class="fil-section-block"
        :class="{ 'is-growable': section === 'prompt' }">
        <!-- The style row sits between the text fields it belongs to and the
             first collapsed block, so it stays reachable with everything below
             it shut. -->
        <div v-if="section === 'agent'" class="fil-single-style-block">
          <button
            class="fil-style-picker-btn"
            :class="{ 'has-styles': activeStylesCount > 0 }"
            @click="isUnifiedStylePickerOpen = true"
          >
            {{ activeStylesSummary }}
          </button>
          <FilButton
            variant="standard"
            label="🧹"
            :title="t('scn_style_clear', 'Clear every selected style')"
            class="fil-style-clear-btn"
            @click="clearAllStyles"
          />

          <StyleBrowser
            v-model:open="isUnifiedStylePickerOpen"
            :sources="styleSources"
            @update:source="(p: { id: string; value: string }) => setValue(p.id, p.value)"
            @clear-all="clearAllStyles"
          />
        </div>

        <FilSection v-if="section !== '_' && section !== 'prompt' && section !== 'format'"
          :title="sectionLabel(String(section))"
          :summary="sectionSummary(String(section))"
          :model-value="isCollapsed(String(section))"
          @update:model-value="(v: boolean) => setCollapsed(String(section), v)" />
        <!-- Skip native widgets — prompt/negative_prompt/custom_style are rendered
             by LiteGraph above the Vue panel and support drag-to-connect natively. -->
        <template v-for="w in specs" :key="w.name">
          <div
            v-if="isWidgetVisible(w)"
            v-show="section === '_' || section === 'prompt' || !isCollapsed(String(section))"
            class="fil-w-row"
            :class="{ 'is-growable': isGrowable(w.name), 'is-linked': isSocketField(w.name) && isLinked(w.name) }"
            :title="isSocketField(w.name) ? fieldTooltip(w) : widgetTooltip(w)">
            <FilTextArea
              v-if="w.name === 'prompt' || w.name === 'negative_prompt' || w.name === 'custom_style'"
              :ref="(el) => setFieldEl(w.name, el)"
              :model-value="String(getValue(w.name, ''))"
              :linked="isLinked(w.name)"
              :placeholder="isLinked(w.name) ? t('scn_field_linked', '🔗 Text comes from the connected node') : formatFieldLabel(w)"
              :rows="2"
              @update:model-value="(v: string) => setValue(w.name, v)"
            />
            <FilSlider v-else-if="w.kind === 'slider'"
              :model-value="Number(getValue(w.name, 0)) || 0"
              :min="w.name === 'video_duration' ? videoDurationBounds().min : (w.min ?? 0)"
              :max="w.name === 'video_duration' ? videoDurationBounds().max : (w.max ?? 1)"
              :step="w.step ?? 1"
              :label="formatFieldLabel(w)" inline-label
              @update:model-value="(v: number) => setValue(w.name, v)" />
            <FilSelect v-else-if="w.name === 'video_camera'"
              :options="w.values || []" :model-value="String(getValue(w.name, 'Auto'))" inline-label
              :option-labels="optionLabels(w.values)"
              :label="formatFieldLabel(w)" @update:model-value="(v: string) => setValue(w.name, v)" />
            <!-- Three chip grids share the Agent block and two more sit under
                 Output; without a label each, a stack of grids reads as one
                 undivided field. -->
            <template v-else-if="w.kind === 'chip_grid'">
              <div class="fil-w-sublabel">{{ formatFieldLabel(w) }}</div>
              <FilChipGrid
                v-if="w.name === 'creative_freedom'"
                :options="w.values || []" :model-value="creativeFreedom" :aria-label="formatFieldLabel(w)"
                :option-labels="creativeLabels" :tooltips="creativeTooltips"
                style="grid-template-columns: repeat(3, minmax(0, 1fr)) minmax(max-content, 1.4fr)"
                @update:model-value="(v: string) => setValue(w.name, v)" />
              <FilChipGrid v-else
                :options="w.values || []" :model-value="String(getValue(w.name, ''))"
                :option-labels="optionLabels(w.values)"
                :columns="w.columns ?? 3" @update:model-value="(v: string) => setValue(w.name, v)" />
            </template>
            <FilChipList v-else-if="w.kind === 'chip_list'"
              :options="w.values || []" :model-value="(getValue(w.name, null) as string | null)"
              :searchable="w.searchable ?? true" @update:model-value="(v: string | null) => setValue(w.name, v)" />
            <FilSegmented v-else-if="w.kind === 'segmented'"
              :options="w.options || []" :model-value="String(getValue(w.name, ''))"
              :option-labels="optionLabels(w.options)"
              :label="formatFieldLabel(w)" @update:model-value="(v: string) => setValue(w.name, v)" />
            <!-- Anything left (the `language` combo) draws as chips too. -->
            <template v-else>
              <div class="fil-w-sublabel">{{ formatFieldLabel(w) }}</div>
              <FilChipGrid
                :options="w.values || []" :model-value="String(getValue(w.name, ''))"
                :option-labels="optionLabels(w.values)"
                :columns="w.columns ?? 3" @update:model-value="(v: string) => setValue(w.name, v)" />
            </template>
          </div>
        </template>
      </div>
    </template>



    <FilSeedRow
      :disabled="isLinked('seed')"
      :display="isLinked('seed') ? '🔗' : seedDisplay"
      :mode="seedMode"
      :field-aria-label="t('sd_aria_seed_value', 'Seed value')"
      :field-title="isLinked('seed') ? t('fld_linked_tt', 'Driven by the connected input — disconnect it to edit here.') : seedMode === 'fixed' ? t('scn_seed_locked', 'Locked seed') : t('scn_seed_auto_random', 'Auto-random — a new seed is generated each run')"
      :labels="{
        random: t('scn_seed_random', 'Random'),
        useLast: t('scn_seed_use_last', 'Use last'),
        newFixed: t('scn_seed_new_fixed', 'New fixed'),
      }"
      :titles="{
        random: t('scn_seed_mode_tt', 'Random generates a new seed each run.'),
        useLast: props.state.lastRunSeed != null ? `${t('scn_seed_use_last_prefix', `Reuse the last run's seed:`)} ${props.state.lastRunSeed}` : t('scn_seed_use_last_tt', 'Reuse the seed from the last executed run.'),
        newFixed: t('scn_seed_new_fixed_tt', 'Generate a new random fixed seed.'),
      }"
      @input-seed="(v: number) => (seedValue = v)"
      @random="setRandomSeed"
      @use-last="useLastSeed"
      @new-fixed="newFixedSeed"
    />
  </div>
</template>

<style scoped>
/* Container surface (glass, radius, blur, shadow) comes from the shared
 * `.fil-node-shell [class$="-root"]` rule in styles/brand.ts — keep only
 * layout here so every node stays in sync. */
.fil-scanner-root {
  display: flex; flex-direction: column; gap: var(--fil-node-gap); padding: var(--fil-node-pad);
  color: var(--fil-text); font-family: ui-sans-serif, system-ui, sans-serif;
  width: 100%; box-sizing: border-box; min-width: 0;
  /* `growable: true` in nodes2/scanner.ts gives the host an explicit height
   * (content height + whatever the user dragged on top of it) — filling it
   * here is what hands those extra pixels to the `.is-growable` rows below.
   * With the host back at `height: auto` (any other node) a percentage height
   * resolves to auto, so this is inert outside growable mode. */
  height: 100%;
}
.fil-section-block { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
.prompt-check {
  flex: none; padding: 6px 9px; border-left: 2px solid #ffbf63; border-radius: 6px;
  background: #201a15; color: #fbf1e4; font-size: 12px; line-height: 1.4;
  overflow-wrap: anywhere;
}
.prompt-check strong { color: #ffbf63; }
.prompt-check ul {
  max-height: 9em; overflow-y: auto; margin: 3px 0 0; padding: 0; list-style: none;
}
.prompt-check li + li { margin-top: 4px; }
.prompt-check li div { color: #dac8b7; white-space: pre-wrap; user-select: text; }
/* The prompt section and its two textareas share the node's spare height. */
.fil-section-block.is-growable { flex: 1 1 auto; min-height: 0; }
.fil-w-row { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.fil-w-row.is-growable { flex: 1 1 auto; min-height: 0; }
/* The field itself is FilTextArea (appearance and the linked/dashed state live
 * there). `:deep` because the growable stretch is this node's business: the
 * widget has no idea it is inside a resizable panel. `min-height` overrides the
 * widget default — the prompt fields start taller than a generic one. */
.fil-w-row :deep(.fil-w-textarea) { min-height: 48px; }
.fil-w-row.is-growable :deep(.fil-w-textarea) { flex: 1 1 auto; height: auto; }
/* Picker and its Clear button share one row: the button carries a broom and
 * nothing else, so the row costs the height of the picker alone. */
.fil-single-style-block { display: flex; gap: 5px; margin: 2px 0 4px 0; min-width: 0; }
.fil-single-style-block .fil-style-picker-btn { flex: 1 1 auto; min-width: 0; }
.fil-style-clear-btn { flex: 0 0 34px; border-radius: var(--fil-pill-radius); }
/* Label above a chip grid — same weight as a row label (FilSelect/FilSegmented
 * use 11px muted), so a grid inside a block reads as one labelled field. */
.fil-w-sublabel {
  font-size: 11px;
  color: var(--fil-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* The seed row is FilSeedRow now — shared with HiResFix. */

/* Opens the style modal; `has-styles` means at least one style is selected.
 *
 * Was a fixed cyan→magenta gradient with a `pulse-neon` @keyframes animation on
 * the active state. Two problems: the gradient ignored the theme entirely (it is
 * cyan even under the orange default and the lime Travelmate), and the animation
 * ran forever on every scanner in the graph — styles/brand.ts states the reason
 * its own theme flourishes are static, "so they don't cost a continuous repaint
 * on a graph with many nodes", and this rule was the exception to that rule.
 * The selected state is now the accent, held still. */
.fil-style-picker-btn {
  flex: 2;
  box-sizing: border-box;
  min-height: var(--fil-control-h);
  border-radius: var(--fil-pill-radius);
  background: var(--fil-pill-bg);
  border: 1px solid var(--fil-pill-border);
  color: var(--fil-text);
  font-family: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 0.12s, border-color 0.12s, box-shadow 0.12s;
}
.fil-style-picker-btn:hover {
  background: var(--fil-surface-3);
  border-color: var(--fil-accent);
}
.fil-style-picker-btn:focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: -2px;
}
.fil-style-picker-btn.has-styles {
  background: color-mix(in srgb, var(--fil-accent) 20%, transparent);
  border-color: var(--fil-accent);
  box-shadow: 0 0 12px color-mix(in srgb, var(--fil-accent) 25%, transparent);
}
.fil-style-picker-btn.has-styles:hover {
  background: color-mix(in srgb, var(--fil-accent) 32%, transparent);
}
</style>
