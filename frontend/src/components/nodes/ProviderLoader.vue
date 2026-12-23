<script setup lang="ts">
/**
 * FiLProviderLoader — provider + model runtime configuration.
 * State lives in `state.nodeState = { provider, model, temperature, ... }`
 * and survives load/save through `addDOMWidget` getValue/setValue.
 *
 * Uses ProviderModelPicker modal for easy provider & model browsing.
 */
import { computed, onMounted, ref, watch } from "vue";
import { FilSlider, FilInfo, FilToggle, FilSection } from "@/components/widgets";
import ProviderLogo from "@/ui/provider/ProviderLogo.vue";
import ProviderModelPicker from "@/components/nodes/ProviderModelPicker.vue";
import { useProviderStore } from "@/stores/providerStore";
import { COMFY_LOCAL_PROVIDER, PROVIDER_LABEL, LOCAL_PROVIDERS } from "@/composables/providerMeta";
import { toast } from "@/stores/toastStore";
import { providerMessage } from "@/composables/providerMessage";
import { useI18n } from "@/composables/useI18n";
import type { FilNodeState } from "@/nodes2/filState";
import { findFilWidget } from "@/nodes2/util";

const props = defineProps<{ state: FilNodeState }>();
const store = useProviderStore();
const { t, state: locale } = useI18n();

const pickerOpen = ref(false);

function field<T>(name: string, fallback: T): { get: () => T; set: (v: T) => void } {
  return {
    get: () => (props.state.nodeState[name] as T) ?? fallback,
    set: (v) => { props.state.nodeState[name] = v; },
  };
}

const provider = computed<string>(() => String(field("provider", "ollama").get()));
function setProvider(v: string) {
  field("provider", "ollama").set(v);
  updateWidgetOptions();
}

const model = computed<string>(() => String(field("model", "(loading...)").get()));
function setModel(v: string) {
  field("model", "(loading...)").set(v);
  updateWidgetOptions();
}

const temperature = computed(() => Number(field("temperature", 0.7).get()));
const maxTokens = computed(() => Number(field("max_tokens", 0).get()));
const rateLimit = computed(() => Number(field("rate_limit_ms", 100).get()));
const maxImageSide = computed(() => Number(field("max_image_side", 1024).get()));
const timeout = computed(() => Number(field("timeout", 10).get()));
const state = props.state;

const isLocalProvider = computed(() => LOCAL_PROVIDERS.has(provider.value));
const isFileProvider = computed(() => provider.value === COMFY_LOCAL_PROVIDER);
const unloadLlm = computed<"ON" | "OFF">({
  get: () => (field("unload_llm", false).get() ? "ON" : "OFF"),
  set: (v: "ON" | "OFF") => field("unload_llm", false).set(v === "ON"),
});

const loading = computed(() => store.isLoading(provider.value));
const probe = computed(() => store.probeState[provider.value]);
const modelListError = computed(() => providerMessage(store.modelsByProvider[provider.value]?.error ?? "", locale.lang));
const ageLabel = computed(() => store.cachedAgeLabel(provider.value, t));

// A workflow can restore its provider after the panel has mounted.
watch(provider, async (requested) => {
  if (!requested) return;
  await loadCatalogue(requested);
});

function isCollapsed(section: string): boolean {
  const stored = (props.state.ui as Record<string, unknown>)[`collapsed_${section}`];
  return stored === undefined ? true : Boolean(stored);
}
function setCollapsed(section: string, collapsed: boolean) {
  (props.state.ui as Record<string, unknown>)[`collapsed_${section}`] = collapsed;
}

function updateWidgetOptions() {
  const node = props.state.node;
  if (!node) return;
  const modelWidget = findFilWidget(node, "model");
  if (!modelWidget) return;
  const models = store.modelsFor(provider.value);
  // Legacy Windows workflows can use backslashes for the same local file.
  if (isFileProvider.value && model.value.includes("\\")) {
    const canonical = model.value.replaceAll("\\", "/");
    if (models.includes(canonical)) state.nodeState.model = canonical;
  }
  const options = models.length ? models : ["(no models)"];
  if (modelWidget.options) {
    modelWidget.options.values = options;
  }
}

function handlePickerSelect(payload: { provider: string; model: string }) {
  setProvider(payload.provider);
  setModel(payload.model);
}

async function loadCatalogue(requested: string) {
  function syncSelection() {
    if (provider.value !== requested) return;
    if (model.value === "(loading...)") {
      setModel(store.modelsFor(requested)[0] ?? "(no models)");
    }
    updateWidgetOptions();
  }
  if (store.modelsFor(requested).length) syncSelection();
  try {
    await store.loadModels(requested);
    syncSelection();
  } catch (err) {
    if (provider.value === requested) toast.error(err instanceof Error ? err.message : String(err));
  }
}

onMounted(() => {
  void store.loadDisplayNames();
  if (provider.value) void loadCatalogue(provider.value);
});

// No background refresh timer here any more. It re-fetched the model list every
// five minutes with `force: true` — bypassing both the store's TTL and the
// backend's cache — once PER NODE, for as long as the workflow was open, and
// whether or not the tab was even in the foreground. Three Provider Loaders on
// one provider meant three calls out to it every five minutes to answer a
// question nobody had asked; on a metered or rate-limited provider that is a
// bill and a 429 for nothing.
//
// What actually needs a fresh list already asks for one: opening the picker
// loads it, its ↻ button forces it, and saving credentials refreshes it. The
// store's five-minute TTL covers everything else.
const displayModel = computed(() => model.value === "(no models)" && locale.lang === "ru" ? "(нет моделей)" : model.value);
const modelFacts = computed(() => {
  const catalogue = store.modelsByProvider[provider.value];
  if (!catalogue) return [];
  let selected = isFileProvider.value ? model.value.replaceAll("\\", "/") : model.value;
  if (!catalogue.list.includes(selected)) {
    // Match metadata on Windows hosts without rewriting a saved workflow.
    if (!isFileProvider.value || !catalogue.windowsPaths) return [];
    const key = selected.toLowerCase();
    const matches = catalogue.list.filter(name => name.toLowerCase() === key);
    if (matches.length !== 1) return [];
    selected = matches[0];
  }

  const facts: { id: string; label: string; title?: string }[] = [];
  if (isLocalProvider.value) {
    facts.push({ id: "local", label: t("pmp_tag_local", "Local") });
  }
  if (catalogue.visionModels.includes(selected)) {
    facts.push({ id: "vision", label: t("pmp_tag_vision", "Vision") });
  }
  if (catalogue.audioModels.includes(selected)) {
    facts.push({ id: "audio", label: t("pmp_chip_audio", "Audio") });
  }
  if (catalogue.verifiedModels.includes(selected)) {
    facts.push({ id: "verified", label: t("pmp_chip_verified", "Verified") });
  }
  if (isFileProvider.value && /\.safetensors$/i.test(selected)) {
    facts.push({ id: "format", label: "Safetensors" });
  }
  const bytes = catalogue.modelSizesBytes?.[selected];
  if (typeof bytes === "number" && Number.isFinite(bytes) && bytes > 0) {
    const gib = bytes >= 1024 ** 3;
    const size = new Intl.NumberFormat(locale.lang, { maximumFractionDigits: 2 }).format(bytes / 1024 ** (gib ? 3 : 2));
    const unit = gib ? t("pmp_gib", "GiB") : t("pmp_mib", "MiB");
    facts.push({ id: "disk-size", label: `${size} ${unit}`, title: t("pmp_disk_size", "Model file size on disk") });
  }
  return facts;
});
</script>

<template>
  <div class="fil-provider-root">
    <!-- Main trigger button opening the full-screen modal picker -->
    <button type="button" class="picker-trigger-btn" @click="pickerOpen = true">
      <ProviderLogo :provider="provider" />
      <span class="provider-identity">
        <span class="trigger-header">
          <span class="provider-badge" :title="ageLabel ? t('prov_models_updated', 'Models updated') + ' · ' + ageLabel : undefined">
            <span class="provider-title">{{ PROVIDER_LABEL[provider] ?? provider }}</span>
          </span>
          <span class="open-icon">{{ locale.lang === 'ru' ? 'Выбрать' : 'Choose' }}
            <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m3 6 5 5 5-5"/></svg>
          </span>
        </span>
        <span class="model-name" :title="displayModel" dir="auto">{{ displayModel }}</span>
        <span v-if="modelFacts.length" class="provider-model-facts">
          <span v-for="fact in modelFacts" :key="fact.id" :data-model-fact="fact.id" :title="fact.title">
            {{ fact.label }}
          </span>
        </span>
      </span>
    </button>

    <FilInfo v-if="loading" :text="t('prov_loading_models', 'Loading models…')" />
    <FilInfo v-else-if="modelListError" :err="true" :text="modelListError" />
    <FilInfo v-else-if="probe && probe.status && probe.status !== 'available'" :err="true" :text="providerMessage(probe.message || probe.status, locale.lang)" />


    <FilToggle v-if="isLocalProvider" :model-value="unloadLlm" :label="t('lbl_unload_llm', '⏏️ Unload LLM after prompt')"
      :title="t('tt_unload_llm', 'Unload the local model after generating the prompt to free memory for image generation.')"
      @update:model-value="(v: 'ON' | 'OFF') => (unloadLlm = v)" />
    <FilSection :title="t('lbl_advanced_settings', '⚙️ Advanced Parameters')"
      :model-value="isCollapsed('advanced')" @update:model-value="(v: boolean) => setCollapsed('advanced', v)" />
    <div v-if="!isCollapsed('advanced')" class="provider-advanced">
      <FilSlider :model-value="temperature" :min="0" :max="2" :step="0.05" :label="t('lbl_temperature', '🌡️ Temperature')" inline-label
        :title="t('tt_temperature', 'Sampling temperature — higher is more creative, lower is more deterministic.')"
        @update:model-value="(v: number) => (state.nodeState.temperature = v)" />
      <FilSlider :model-value="maxTokens" :min="0" :max="65536" :step="1" :label="t('lbl_max_tokens', '🔢 Max tokens')" inline-label
        :title="isFileProvider ? t('tt_local_llm_max_tokens', 'Maximum tokens in the response. 0 uses the default of 2048.')
          : t('tt_provider_max_tokens', 'Maximum tokens in the response. 0 = provider default (no explicit limit).')"
        @update:model-value="(v: number) => (state.nodeState.max_tokens = v)" />
      <FilSlider v-if="!isFileProvider" :model-value="rateLimit" :min="0" :max="5000" :step="10" :label="t('lbl_rate_limit', '⏱️ Rate limit')" inline-label
        :title="t('tt_rate_limit', 'Minimum delay between requests to this provider, to avoid rate limiting.')"
        @update:model-value="(v: number) => (state.nodeState.rate_limit_ms = v)" />
      <FilSlider v-if="!isFileProvider" :model-value="timeout" :min="1" :max="120" :step="1" :label="t('lbl_timeout', '⏳ Timeout (s)')" inline-label
        :title="t('tt_provider_timeout', 'Maximum time in seconds to wait for provider response (default 10s).')"
        @update:model-value="(v: number) => (state.nodeState.timeout = v)" />
      <FilSlider :model-value="maxImageSide" :min="128" :max="4096" :step="64" :label="t('lbl_max_image_side', '🖼️ Max image side')" inline-label
        :title="t('tt_max_image_side', 'Images are downscaled so their longest side does not exceed this value.')"
        @update:model-value="(v: number) => (state.nodeState.max_image_side = v)" />
    </div>

    <!-- Fullscreen Provider & Model Modal Picker -->
    <ProviderModelPicker
      v-model:open="pickerOpen"
      :provider="provider"
      :model="model"
      @select="handlePickerSelect"
    />
  </div>
</template>

<style scoped>
.fil-provider-root { width: 100%; box-sizing: border-box; min-width: 0;
  display: flex; flex-direction: column; gap: var(--fil-node-gap); padding: var(--fil-node-pad);
  color: var(--fil-text); font-family: ui-sans-serif, system-ui, sans-serif;
  min-width: 0;
}

.picker-trigger-btn {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  background: var(--fil-panel-alt);
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-field-radius);
  color: var(--fil-text);
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s ease, background 0.15s ease;
  outline: none;
}

.picker-trigger-btn:hover {
  border-color: var(--fil-accent);
  background: var(--fil-pill-bg);
}

.picker-trigger-btn:focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: 1px;
  border-color: var(--fil-accent);
}

.trigger-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  width: 100%;
  gap: 8px;
}

.provider-badge {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 8px;
  font-weight: 600;
  font-size: 13px;
  color: var(--fil-accent-text);
}

.provider-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.open-icon {
  flex: none;
  font-size: 11px;
  background: var(--fil-pill-bg);
  padding: 2px 6px;
  border-radius: 4px;
  color: var(--fil-text);
}

.fil-provider-root .picker-trigger-btn {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  container-type: inline-size;
}
.provider-identity { display:grid; min-width:0; gap:5px; }
.provider-identity .open-icon { display:inline-flex; align-items:center; gap:4px; }
.provider-identity .model-name {
  font-size: 13px;
  font-weight: 650;
  line-height: 1.35;
  overflow-wrap: anywhere;
  color: var(--fil-text);
}
.fil-provider-root .picker-trigger-btn .provider-title {
  color: var(--fil-muted);
  font-size: 12px;
}
.fil-provider-root .picker-trigger-btn .provider-logo {
  width: 40px;
  height: 40px;
  padding: 8px;
  border-radius: 12px;
  background: linear-gradient(140deg, #303932, #101411);
  border-color: #414b42;
}
@container (max-width: 325px) {
  .fil-provider-root .picker-trigger-btn .provider-logo { width: 30px; height: 30px; padding: 5px; }
}

.provider-model-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.provider-model-facts > span {
  padding: 2px 6px;
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-field-radius);
  background: var(--fil-pill-bg);
  color: var(--fil-text);
  font-size: 10px;
  line-height: 1.25;
}

.provider-model-facts > [data-model-fact="vision"],
.provider-model-facts > [data-model-fact="audio"] {
  color: var(--fil-accent-text);
}
</style>
