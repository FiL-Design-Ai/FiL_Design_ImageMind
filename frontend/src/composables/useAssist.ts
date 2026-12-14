/**
 * The assist ops (rephrase / densify / expand) shared by the Prompt Director
 * and the Prompter panels, plus the graph plumbing their buttons need:
 * provider/model/dials read off the `config` link's origin node, the disabled
 * state flipped per-instance through onConnectionsChange, and a busy spinner
 * while the `/director_assist` call runs.
 */
import { graphLink, inputConnected, inputLinkId } from "@/nodes2/graphAccess";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue";
import { providerApi } from "@/api/client";
import { useI18n } from "@/composables/useI18n";
import type { IconName } from "@/composables/icons";
import { findFilWidget } from "@/nodes2/util";
import { instructionDefaults } from "@/nodes2/directorDefaults";
import { toast } from "@/stores/toastStore";
import type { LGraphNode } from "@/types/comfy";

export interface AssistOp {
  id: "rephrase" | "densify" | "expand";
  icon: IconName;
  ttKey: string;
  ttFallback: string;
}

export type AssistStyle = "neutral" | "photorealism" | "cinematic" | "anime" | "precise" | "creative" | "minimal";
export type AssistLength = "concise" | "balanced" | "detailed" | "targeted" | "comprehensive";
export type AssistLanguage = "auto" | "en" | "ru";

export interface AssistSettings {
  style: AssistStyle;
  creativity: number;
  length: AssistLength;
  target_language: AssistLanguage;
  preview_all?: boolean;
}

export const DEFAULT_PROMPT_SETTINGS: AssistSettings = {
  style: "neutral",
  creativity: 0.7,
  length: "balanced",
  target_language: "auto",
};

export const DEFAULT_INSTRUCTION_SETTINGS: AssistSettings = { ...instructionDefaults };

export const DEFAULT_ASSIST_SETTINGS: AssistSettings = DEFAULT_PROMPT_SETTINGS;

const STORAGE_KEY_DEFAULT_SETTINGS = "fil_assist_default_settings";

export const ASSIST_OPS: AssistOp[] = [
  { id: "rephrase", icon: "repeat", ttKey: "pda_rephrase_tt", ttFallback: "Rephrase — same meaning, clearer wording." },
  { id: "densify", icon: "contract", ttKey: "pda_densify_tt", ttFallback: "Densify — shorter and denser, no filler." },
  { id: "expand", icon: "expand", ttKey: "pda_expand_tt", ttFallback: "Expand — add light, material, optics, depth." },
];

// The hook is untyped on LGraphNode (index signature only), hence the narrow
// cast — same shape LGraphNodePrototype declares it.
type ConnectionsChangeHook = (...args: unknown[]) => unknown;

function findProviderNode(node: LGraphNode | undefined): LGraphNode | null {
  const graph = node?.graph;
  let linkId = inputLinkId(node, "config");
  const seen = new Set<string | number>();
  while (linkId != null && !seen.has(linkId)) {
    seen.add(linkId);
    const link = graphLink(graph, linkId);
    if (link?.origin_id == null) return null;
    const origin = graph?.getNodeById?.(link.origin_id);
    if (!origin || origin.mode === 2 || link.origin_slot !== 0) return null;
    const kind = origin.comfyClass ?? origin.type;
    if (kind === "FiLProviderLoader") return origin.mode === 4 ? null : origin;
    if (kind === "FiLShowAny") linkId = inputLinkId(origin, "source");
    else if (kind === "Reroute") linkId = inputLinkId(origin, 0);
    else return null;
  }
  return null;
}

export function useAssist(
  getNode: () => LGraphNode | undefined,
  text: Ref<string>,
  editable: Ref<boolean>,
  context: "instruction" | "prompt" = "instruction",
) {
  const { t } = useI18n();

  const configLinked = ref(false);
  function refreshConfigLinked() {
    const node = getNode();
    configLinked.value = inputConnected(node, "config");
  }

  const busyOp = ref<string | null>(null);
  const review = ref<{ requested: string; proposal: string } | null>(null);
  let active = true;

  // Text history stack (undo / redo)
  const history = ref<string[]>([text.value]);
  const historyIndex = ref<number>(0);
  let isApplyingHistory = false;
  let debounceTimer: ReturnType<typeof setTimeout> | null = null;

  function commitText(val: string) {
    if (debounceTimer) {
      clearTimeout(debounceTimer);
      debounceTimer = null;
    }
    if (history.value[historyIndex.value] === val) return;
    const next = history.value.slice(0, historyIndex.value + 1);
    next.push(val);
    if (next.length > 50) next.shift();
    history.value = next;
    historyIndex.value = next.length - 1;
  }

  watch(
    () => text.value,
    (newVal) => {
      if (isApplyingHistory) return;
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        commitText(newVal);
      }, 400);
    },
  );

  const canUndo = computed(() => editable.value && historyIndex.value > 0);
  const canRedo = computed(() => editable.value && historyIndex.value < history.value.length - 1);

  function undo() {
    if (debounceTimer) {
      commitText(text.value);
    }
    if (historyIndex.value <= 0 || !editable.value) return;
    historyIndex.value--;
    isApplyingHistory = true;
    text.value = history.value[historyIndex.value];
    nextTick(() => {
      isApplyingHistory = false;
    });
  }

  function redo() {
    if (historyIndex.value >= history.value.length - 1 || !editable.value) return;
    historyIndex.value++;
    isApplyingHistory = true;
    text.value = history.value[historyIndex.value];
    nextTick(() => {
      isApplyingHistory = false;
    });
  }

  function resolveProviderConfig() {
    const origin = findProviderNode(getNode());
    if (!origin) return null;
    const provider = String(findFilWidget(origin, "provider")?.value ?? "").trim();
    const model = String(findFilWidget(origin, "model")?.value ?? "").trim();
    if (!provider || !model) return null;
    const temperature = Number(findFilWidget(origin, "temperature")?.value);
    const rateLimit = Number(findFilWidget(origin, "rate_limit_ms")?.value);
    const timeout = Number(findFilWidget(origin, "timeout")?.value);
    return {
      provider,
      model,
      temperature: Number.isFinite(temperature) ? temperature : undefined,
      rate_limit_ms: Number.isFinite(rateLimit) ? rateLimit : undefined,
      timeout: Number.isFinite(timeout) ? timeout : undefined,
      unload_llm: findFilWidget(origin, "unload_llm")?.value === true,
    };
  }

  const defaultSettings = context === "prompt" ? DEFAULT_PROMPT_SETTINGS : DEFAULT_INSTRUCTION_SETTINGS;
  const storageKey = `${STORAGE_KEY_DEFAULT_SETTINGS}_${context}`;
  const propKey = context === "prompt" ? "fil_assist_prompt_settings" : "fil_assist_instruction_settings";

  function getInitialSettings(): AssistSettings {
    const node = getNode();
    const nodeProps = node?.properties as Record<string, unknown> | undefined;
    const fromProp = nodeProps?.[propKey] ?? nodeProps?.fil_assist_settings;
    if (fromProp && typeof fromProp === "object") {
      return { ...defaultSettings, ...(fromProp as Partial<AssistSettings>) };
    }
    try {
      const stored = localStorage.getItem(storageKey) ?? localStorage.getItem(STORAGE_KEY_DEFAULT_SETTINGS);
      if (stored) {
        return { ...defaultSettings, ...JSON.parse(stored) };
      }
    } catch {
      // ignore JSON parse or access errors
    }
    return { ...defaultSettings };
  }

  const settings = ref<AssistSettings>(getInitialSettings());
  let restoringSettings = false;

  function restoreSettings() {
    restoringSettings = true;
    try {
      settings.value = getInitialSettings();
    } finally {
      restoringSettings = false;
    }
  }

  watch(
    settings,
    (val) => {
      if (restoringSettings) return;
      const node = getNode();
      if (node) {
        if (!node.properties) node.properties = {};
        (node.properties as Record<string, unknown>)[propKey] = { ...val };
      }
    },
    { deep: true, flush: "sync" },
  );

  function saveAsDefault() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(settings.value));
      toast.success(t("pda_saved_default", "Assist settings saved as default for new nodes."));
    } catch (e) {
      toast.error(String(e));
    }
  }

  function resetToDefaults() {
    settings.value = { ...defaultSettings };
    toast.info(t("pda_reset_defaults", "Assist settings reset to factory defaults."));
  }

  function applyText(value: string) {
    commitText(text.value);
    commitText(value);
    isApplyingHistory = true;
    text.value = value;
    nextTick(() => { isApplyingHistory = false; });
  }

  function applyReview() {
    if (review.value && editable.value) applyText(review.value.proposal);
    review.value = null;
  }

  async function assist(op: AssistOp) {
    if (busyOp.value || review.value || !editable.value) return;
    const cfg = resolveProviderConfig();
    if (!cfg) {
      toast.error(t("pda_no_config", "Assist buttons need a Provider Loader wired into config."));
      return;
    }
    if (!text.value.trim()) {
      toast.warning(t("pda_empty", "Type some text first — there is nothing to rewrite."));
      return;
    }
    restoreSettings();
    const requested = text.value;
    const preview = context === "instruction" && (op.id === "expand" || settings.value.preview_all === true);
    commitText(requested);
    busyOp.value = op.id;
    try {
      const res = await providerApi.directorAssist({
        operation: op.id,
        text: requested,
        context,
        ...cfg,
        style: settings.value.style,
        length: settings.value.length,
        target_language: settings.value.target_language,
        temperature: settings.value.creativity ?? cfg.temperature,
      });
      if (!active || !editable.value) return;
      if (res.result) {
        if (text.value !== requested || preview) {
          review.value = { requested, proposal: res.result };
        } else {
          applyText(res.result);
        }
      } else {
        toast.error(res.error ?? t("pda_failed", "Assist call failed."));
      }
    } catch (err) {
      if (active) toast.error(String((err as Error)?.message ?? err));
    } finally {
      busyOp.value = null;
    }
  }

  // LiteGraph only announces link changes through onConnectionsChange; patch
  // it per instance so the disabled state flips on connect and disconnect.
  let originalOnConnectionsChange: ConnectionsChangeHook | null = null;
  onMounted(() => {
    refreshConfigLinked();
    const node = getNode() as (LGraphNode & { onConnectionsChange?: ConnectionsChangeHook }) | undefined;
    if (node) {
      const existing = node.onConnectionsChange ?? null;
      originalOnConnectionsChange = existing;
      node.onConnectionsChange = function (...args: unknown[]) {
        const result = existing?.apply(this, args);
        refreshConfigLinked();
        return result;
      };
    }
  });
  onBeforeUnmount(() => {
    active = false;
    if (debounceTimer) {
      clearTimeout(debounceTimer);
      debounceTimer = null;
    }
    const node = getNode() as (LGraphNode & { onConnectionsChange?: ConnectionsChangeHook }) | undefined;
    if (node && originalOnConnectionsChange) node.onConnectionsChange = originalOnConnectionsChange;
  });

  return {
    configLinked, busyOp, assist, canUndo, canRedo, undo, redo, commitText,
    settings, restoreSettings, saveAsDefault, resetToDefaults, review, applyReview,
  };
}
