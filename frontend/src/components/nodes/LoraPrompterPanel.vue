<script setup lang="ts">
/**
 * FiLLoraPrompter — Dynamic LoRA prompt composer with interactive trigger chips.
 * Shows available trigger words as clickable chips that toggle into the prompt.
 */
import { graphLink, inputConnected, inputLinkId } from "@/nodes2/graphAccess";
import { computed, reactive, toRaw, ref, watch } from "vue";
import { usePanelText } from "@/composables/usePanelText";
import { triggerSources } from "@/ui/lora/triggerSources";
import LoraArt from "@/ui/lora/LoraArt.vue";
import { stackDisplayNames } from "@/nodes2/loraNames";
import { FilTextArea } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { LORA_PROMPTER_SOCKET_INPUTS } from "@/nodes2/nodes/lora_prompter";
import type { FilNodeState } from "@/nodes2/filState";
import { findFilWidget } from "@/nodes2/util";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();
const tr = usePanelText();

const { setFieldEl, isLinked } = useWidgetSockets(props.state, LORA_PROMPTER_SOCKET_INPUTS);

function stringField(name: string, fallback: string) {
  return computed({
    get: () => String(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback),
    set: (v: string) => {
      props.state.nodeState[name] = v;
    },
  });
}

const prompt = stringField("prompt", "");
const rawTriggers = stringField("triggers", "");

/**
 * Split comma, newline or semicolon separated trigger words into clean list.
 */
function parseTriggerWords(raw: string): string[] {
  if (!raw || !raw.trim()) return [];
  const tokens = raw.split(/[\n,;]+/);
  const seen = new Set<string>();
  const result: string[] = [];
  for (const tok of tokens) {
    const clean = tok.trim();
    if (clean && !seen.has(clean.toLowerCase())) {
      seen.add(clean.toLowerCase());
      result.push(clean);
    }
  }
  return result;
}

/**
 * A local text source can be read before execution. For other sources the
 * last result is authoritative until the wire changes.
 */
const loaderGroups = computed(() => {
  void props.state.ui.linkVersion;
  const node = toRaw(props.state.node);
  const graph = node?.graph;
  const link = graphLink(graph, inputLinkId(node, "triggers"));
  if (!graph || link?.origin_id == null || link.origin_slot !== 2) return;
  const source = graph.getNodeById?.(link.origin_id);
  if (!source || (source.comfyClass ?? source.type) !== "FiLLoraLoader") return;
  const rows = triggerSources.get(toRaw(source))?.value;
  if (!rows) return;
  const names = stackDisplayNames(rows.map(row => row.name));
  return rows.map(({ name, words }, i) => ({
    name, title: names[i], words: parseTriggerWords(words),
  })).filter(group => group.words.length);
});

const triggerList = computed<string[]>(() => {
  if (loaderGroups.value?.length) return parseTriggerWords(loaderGroups.value.flatMap(g => g.words).join(","));
  void props.state.ui.linkVersion;
  const node = toRaw(props.state.node);
  const triggerLinkId = inputLinkId(node, "triggers");
  if (!isLinked("triggers")) return parseTriggerWords(rawTriggers.value);

  const graph = node?.graph;
  const runtime = props.state.ui.runtimeTriggers;
  const hasRuntime = typeof runtime === "string" && props.state.ui.runtimeTriggerLink === triggerLinkId;
  if (graph && triggerLinkId != null) {
    const link = graphLink(graph, triggerLinkId);
    if (link?.origin_id != null) {
      const originNode = graph.getNodeById?.(link.origin_id);
      if (originNode) {
        const type = originNode.comfyClass ?? originNode.type;
        // A text pass-through can be previewed from its local widget only
        // when there is no second wire overriding that widget.
        const local = type === "FiLPrompter" ? "prompt"
          : type === "PrimitiveNode" || type === "PrimitiveString" || type === "PrimitiveStringMultiline" ? "value" : undefined;
        if (local && !inputConnected(originNode, local)) {
          const state = originNode._filPrompterState as FilNodeState | undefined;
          const live = type === "FiLPrompter" && state ? reactive(state).nodeState.prompt : undefined;
          const value = typeof live === "string" ? live : findFilWidget(originNode, local)?.value;
          if (typeof value === "string") return parseTriggerWords(value);
        }
        if (!local && !hasRuntime) {
          const w = originNode.widgets?.find((item) => item.name === "triggers" || item.name === "text");
          if (typeof w?.value === "string") return parseTriggerWords(w.value);
        }
      }
    }
  }

  return hasRuntime ? parseTriggerWords(runtime) : [];
});

/**
 * Check if a trigger word is already present in prompt text (case-insensitive whole phrase match).
 */
const groups = computed(() => loaderGroups.value?.length
  ? loaderGroups.value : [{ name: "", title: "", words: triggerList.value }]);
const previewPrefs = { numbers: false, zoom: "click", zoomSize: 512 } as const;

const filter = ref("");
const selectedOnly = ref(false);
const filterable = computed(() => groups.value.length >= 5 || triggerList.value.length >= 10);
const selectedCount = computed(() => triggerList.value.filter(word => isTriggerActive(word)).length);
const query = computed(() => filter.value.toLowerCase().trim());
const visibleGroups = computed(() => {
  if (!query.value && !selectedOnly.value) return groups.value;
  return groups.value.map(group => {
    const matchesName = group.name.toLowerCase().includes(query.value);
    const words = group.words.filter(word => (matchesName || word.toLowerCase().includes(query.value))
      && (!selectedOnly.value || isTriggerActive(word)));
    return { ...group, words };
  }).filter(group => group.words.length);
});
const visibleWords = computed(() => parseTriggerWords(visibleGroups.value.flatMap(g => g.words).join(",")));
function resetFilter() { filter.value = ""; selectedOnly.value = false; }
watch(filterable, enabled => { if (!enabled) resetFilter(); });


// Match complete phrases in one pass. A short trigger such as "polaroid"
// must not steal a word from a longer trigger in the same stack.
const matches = computed(() => {
  const tokens = [...triggerList.value].sort((a,b) => b.length - a.length)
    .map(word => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!tokens.length) return [];
  const pattern = new RegExp("(?:^|[,\\s])(" + tokens.join("|") + ")(?=[,\\s]|$)", "gi");
  return [...prompt.value.matchAll(pattern)].map(match => {
    const end = match.index + match[0].length;
    return { start: end - match[1].length, end, key: match[1].toLowerCase() };
  });
});
const activeKeys = computed(() => new Set(matches.value.map(hit => hit.key)));
watch(selectedCount, count => { if (!count) selectedOnly.value = false; });
function isTriggerActive(trigger: string): boolean {
  return activeKeys.value.has(trigger.toLowerCase());
}

function removeWords(words: string[]) {
  const keys = new Set(words.map(word => word.toLowerCase()));
  let text = prompt.value;
  for (const hit of [...matches.value].reverse()) {
    if (!keys.has(hit.key)) continue;
    const left = text.slice(0, hit.start);
    const right = text.slice(hit.end);
    if (/^[ \t]*,/.test(right)) text = left + right.replace(/^[ \t]*,[ \t]*/, "");
    else if (!right.trim()) text = left.replace(/[,\s]+$/, "");
    else text = left + right.replace(/^[ \t]+/, "");
  }
  prompt.value = text.trim();
}

function toggleTrigger(trigger: string) {
  if (isTriggerActive(trigger)) removeWords([trigger]);
  else prompt.value = [trigger, prompt.value.trim()].filter(Boolean).join(", ");
}

/**
 * Add all available triggers that are not yet active into the prompt.
 */
function addAllTriggers() {
  const current = prompt.value.trim();
  const missing = visibleWords.value.filter((trig) => !isTriggerActive(trig));
  if (missing.length === 0) return;
  const prefix = missing.join(", ");
  prompt.value = current ? `${prefix}, ${current}` : prefix;
}

/**
 * Cleanly remove all known triggers from the prompt.
 */
function clearAllTriggers() {
  removeWords(visibleWords.value);
}
</script>

<template>
  <div class="fil-lp-root">
    <!-- Trigger Chips Header & Strip -->
    <div class="fil-lp-trigger-box">
      <div class="fil-lp-trigger-header" data-fil-field="triggers">
        <div class="fil-lp-trigger-title">
          <span class="fil-lp-icon">🧬</span>
          <span>{{ t("lp_triggers_title", "LoRA Triggers") }}</span>
          <span class="fil-lp-badge" v-if="triggerList.length > 0">{{ triggerList.length }}</span>
        </div>
        <div v-if="triggerList.length > 0" class="fil-lp-actions">
          <button
            type="button"
            class="fil-lp-action-btn"
            :disabled="selectedOnly || !visibleWords.length"
            @click="addAllTriggers"
            :title="query ? tr('Add matching words','Добавить найденные триггеры') : t('lp_add_all_tt', 'Add all trigger words to the prompt')"
          >
            + {{ query ? tr("Matches", "Найденные") : t("lp_add_all", "All") }}
          </button>
          <button
            type="button"
            class="fil-lp-action-btn"
            :disabled="!visibleWords.length"
            @click="clearAllTriggers"
            :title="query ? tr('Remove matching words','Убрать найденные триггеры') : t('lp_clear_all_tt', 'Remove all trigger words from the prompt')"
          >
            − {{ query ? tr("Matches", "Найденные") : t("lp_clear_all", "Clear") }}
          </button>
        </div>
      </div>

      <div v-if="filterable" class="lp-filter">
        <input v-model="filter" type="search" :placeholder="tr('LoRA or trigger…','LoRA или триггер…')"
          :aria-label="tr('Find LoRA or trigger','Найти LoRA или триггер')" spellcheck="false" @keydown.stop />
        <button type="button" :aria-pressed="selectedOnly" :disabled="!selectedCount"
          @click="selectedOnly = !selectedOnly">{{ tr('In prompt','В промпте') }} · {{ selectedCount }}</button>
      </div>
      <div v-if="triggerList.length" class="fil-lp-groups" @wheel.stop>
        <button type="button" v-if="!visibleGroups.length" class="fil-lp-action-btn" @click="resetFilter">
          {{ tr("No matches · Reset", "Ничего не найдено · Сбросить") }}
        </button>
        <div v-for="(group, index) in visibleGroups" :key="group.name + index" :class="{ 'fil-lp-source': group.name }">
          <LoraArt v-if="group.name" :name="group.name" :prefs="previewPrefs" :index="index+1" />
          <div class="fil-lp-words">
            <strong v-if="group.name" :title="group.name">{{ group.title }}</strong>
            <div class="fil-lp-chips-strip">
              <button
                v-for="trig in group.words"
                :key="trig"
                type="button"
                class="fil-lp-chip"
                :aria-pressed="isTriggerActive(trig)"
                :class="{ 'is-active': isTriggerActive(trig) }"
                @click="toggleTrigger(trig)"
                :title="isTriggerActive(trig) ? t('lp_chip_remove_tt', 'Click to remove trigger from prompt') : t('lp_chip_add_tt', 'Click to add trigger to prompt')"
              >
                <span class="fil-lp-chip-mark">{{ isTriggerActive(trig) ? '✓' : '+' }}</span>
                <span class="fil-lp-chip-text">{{ trig }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>

      <!-- Empty State -->
      <div v-else class="fil-lp-empty-triggers">
        <span>{{ t("lp_connect_hint", "Connect `triggers` from 🧬 LoRA Loader to pick triggers by click") }}</span>
      </div>
    </div>

    <!-- Prompt Text Editor -->
    <div class="fil-lp-prompt-container">
      <FilTextArea
        :ref="(el: unknown) => setFieldEl('prompt', el)"
        class="fil-lp-grow"
        v-model="prompt"
        :rows="4"
        toolbar
        :linked="isLinked('prompt')"
        :placeholder="t('lp_prompt_ph', 'Type your prompt here or click triggers above to insert…')"
        :title="t('lp_prompt_tt', 'Assembled prompt string passed downstream.')"
      />
    </div>
  </div>
</template>

<style scoped>
.fil-lp-root {
  width: 100%;
  height: 100%;
  box-sizing: border-box;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: var(--fil-node-pad);
  color: var(--fil-text);
  font-family: ui-sans-serif, system-ui, sans-serif;
}

.fil-lp-trigger-box {
  display: flex;
  flex-direction: column;
  gap: 5px;
  background: rgba(15, 23, 42, 0.45);
  border: 1px solid var(--fil-border, rgba(255, 255, 255, 0.1));
  border-radius: var(--fil-radius, 6px);
  padding: 6px 8px;
  min-width: 0;
}

.fil-lp-trigger-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.fil-lp-trigger-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #a78bfa;
}

.fil-lp-icon {
  font-size: 12px;
}

.fil-lp-badge {
  background: rgba(167, 139, 250, 0.2);
  color: #c4b5fd;
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 9999px;
  font-weight: 700;
}

.fil-lp-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.fil-lp-action-btn {
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.12);
  color: var(--fil-text-dim, #94a3b8);
  border-radius: 4px;
  font-size: 10px;
  padding: 2px 6px;
  cursor: pointer;
  transition: all 0.15s ease;
}

.fil-lp-action-btn:hover {
  border-color: #a78bfa;
  color: #f1f5f9;
  background: rgba(167, 139, 250, 0.15);
}

.lp-filter { display:flex; gap:6px; }
.lp-filter input, .lp-filter button {
  padding: 5px 8px;
  border-radius: 6px;
  border: 1px solid var(--fil-border);
  background: var(--fil-panel-alt);
  font-size: 11px;
  color: var(--fil-text);
}
.lp-filter input { min-width:0; flex:1; }
.lp-filter button { cursor:pointer; color:var(--fil-accent-text); }
.lp-filter button[aria-pressed=true] { background:var(--fil-accent); color:var(--fil-accent-ink); }
.lp-filter button:disabled { color:var(--fil-muted); cursor:default; }
.fil-lp-groups { display:grid; gap:5px; max-height:300px; overflow:auto; scrollbar-width:thin; overscroll-behavior:contain; }
.fil-lp-groups .fil-lp-chips-strip { max-height:none; overflow:visible; }
.fil-lp-groups .fil-lp-chip-text { white-space:normal; overflow-wrap:anywhere; text-align:left; }
.fil-lp-source {
  display:grid;
  grid-template-columns:52px minmax(0,1fr);
  gap:10px;
  padding:6px;
  background:#161916;
  border:1px solid var(--fil-border);
  border-radius:8px;
}
.fil-lp-source .studio-art { min-height:52px; }
.fil-lp-words { min-width:0; }
.fil-lp-words strong {
  display:block;
  font-size:12px;
  line-height:22px;
  overflow:hidden;
  text-overflow:ellipsis;
  white-space:nowrap;
}
.fil-lp-source .fil-lp-chip { max-width:100%; overflow-wrap:anywhere; white-space:normal; }
.fil-lp-chips-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  max-height: 90px;
  overflow-y: auto;
  min-width: 0;
  padding-top: 2px;
}

.fil-lp-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: rgba(30, 41, 59, 0.7);
  border: 1px solid rgba(255, 255, 255, 0.14);
  color: #cbd5e1;
  border-radius: 12px;
  font-size: 11px;
  padding: 3px 8px;
  cursor: pointer;
  user-select: none;
  transition: all 0.15s ease;
  min-width: 0;
  max-width: 100%;
}

.fil-lp-chip:hover {
  border-color: #a78bfa;
  background: rgba(167, 139, 250, 0.15);
  color: #fff;
}

.fil-lp-chip.is-active {
  background: linear-gradient(135deg, rgba(167, 139, 250, 0.35) 0%, rgba(99, 102, 241, 0.45) 100%);
  border-color: #a78bfa;
  color: #f8fafc;
  font-weight: 500;
  box-shadow: 0 0 8px rgba(167, 139, 250, 0.3);
}

.fil-lp-chip-mark {
  font-size: 10px;
  font-weight: 700;
  color: #a78bfa;
}

.fil-lp-chip.is-active .fil-lp-chip-mark {
  color: #2dd4bf;
}

.fil-lp-chip-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fil-lp-empty-triggers {
  font-size: 10.5px;
  color: var(--fil-text-dim, #64748b);
  font-style: italic;
  padding: 2px 0;
}

.fil-lp-prompt-container {
  flex: 1 1 auto;
  min-height: 70px;
  display: flex;
  flex-direction: column;
}

.fil-lp-grow {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 60px;
}
</style>
