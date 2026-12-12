import { defineAsyncComponent, reactive } from "vue";
import type { ComfyNodeData, LGraphNode, LGraphNodeType } from "@/types/comfy";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import type { FilNodeState } from "@/nodes2/filState";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { type ComfyLikeWidget, createSyncedNodeState, findFilWidget, hideWidget, randomSeed, sanitizeWidgetValue } from "@/nodes2/util";
import { exposeWidgetInputSockets, installWidgetSocketSync } from "@/nodes2/widgetInputSockets";
import { applyFxComposables } from "@/nodes2/applyFxComposables";
import { FIL_STATE_KEY, installFilStatePersistence, restoreFilState } from "@/nodes2/statePersistence";

const OpticScannerVue = defineAsyncComponent(() => import("@/components/nodes/OpticScanner.vue"));

type PromptWarning = { code: string; detail: string; frame: number };
export interface ScannerState extends FilNodeState {
  promptWarnings?: PromptWarning[];
}

/**
 * Text fields that also accept a link from another node (a prompt builder, a
 * "String" primitive, another Scanner's `prompt` output, …). Their sockets are
 * re-exposed by `exposeWidgetInputSockets` — hiding the native widget hides its
 * socket too — and OpticScanner.vue lines each dot up with its own field and
 * greys the field out while a link drives it.
 */
export const SCANNER_TEXT_INPUTS = ["prompt", "negative_prompt", "custom_style"];

/** Name of the DOM widget carrying the Vue panel. */
const VIEW_WIDGET = "fil_scanner_view";

// Order used by workflows saved before `fil_state`, with optional Scene Map
// widgets and a trailing DOM widget value.
const POSITIONAL_WIDGETS = [
  "agent", "agent_focus", "detail_level", "language", "model_type", "video_duration",
  "video_aspect", "video_sound", "video_camera", "prompt_mode",
  "photo_style", "nsfw_photo_style", "art_style", "nsfw_art_style",
  "seed", "control_after_generate", "response_format",
  "prompt", "negative_prompt", "custom_style", "scene_map", "scene_map_enabled", "creative_freedom",
] as const;

function readPositionalWidgets(info: Record<string, unknown> | undefined): Record<string, unknown> | undefined {
  const values = info?.widgets_values;
  if (info?.[FIL_STATE_KEY] || !Array.isArray(values)) return;
  const fields = typeof values.at(-1) === "object" ? values.slice(0, -1) : values;
  if (![20, 22, POSITIONAL_WIDGETS.length].includes(fields.length)) return;
  const keys = POSITIONAL_WIDGETS.slice(0, fields.length);
  const valid = keys.every((key, index) => {
    const value = fields[index];
    if (key === "response_format") return value === "text" || value === "tags" || value === "json";
    if (key === "scene_map_enabled") return typeof value === "boolean";
    if (key === "seed" || key === "video_duration") return typeof value === "number";
    return typeof value === "string";
  });
  if (valid) return Object.fromEntries(keys.map((key, index) => [key, fields[index]]));
}

/**
 * Hide every native widget so nothing is drawn on the canvas behind the panel —
 * except the panel's own DOM widget.
 *
 * LiteGraph's layout pass skips hidden widgets (`getLayoutWidgets()`), so
 * hiding the panel widget drops the panel's height out of `node.computeSize()`.
 * `onConfigure` runs *after* the DOM widget has been added, and the blanket
 * loop this replaces caught it: a scanner restored from a saved workflow
 * reported a 74px content height for a 1062px panel, and the box the user got
 * was whatever the file happened to have saved (verified live on 1.47.10).
 */
function hideNativeWidgets(node: { widgets?: unknown[] }): void {
  for (const w of ((node.widgets || []) as ComfyLikeWidget[])) {
    if (w.name === VIEW_WIDGET) continue;
    hideWidget(w);
  }
}

export const scannerNode: NodeModule = {
  id: "FiLOpticScanner",
  register(nodeType: LGraphNodeType, _nodeData: ComfyNodeData): void {
    registerStyledNode(nodeType, {
      // Height kept LOW on purpose — computeSize() (~660px real content)
      // always wins via Math.max in domWidgetHost.ts, so a buffer above it
      // here would just be dead space at the bottom. Width is the actual
      // reason this floor exists (computeSize()'s own width guess ignores it).
      minSize: [380, 300],
      family: "llm",
      description: "Image analysis or text-idea expansion into a generation prompt.",
      badges: [{ text: "LLM", color: "#7c5cfc", text_color: "#fff" }],
    });

    const proto = nodeType as {
      prototype: {
        configure?: (info: Record<string, unknown>, ...args: unknown[]) => unknown;
        onNodeCreated?: (...a: unknown[]) => unknown;
        onConfigure?: (...a: unknown[]) => unknown;
        onExecuted?: (...a: unknown[]) => unknown;
        onRemoved?: (...a: unknown[]) => unknown;
      };
    };
    const p = proto.prototype;
    const originalConfigureNode = p.configure;
    const positional = new WeakMap<LGraphNode, Record<string, unknown>>();
    if (originalConfigureNode) {
      p.configure = function (this: LGraphNode, info, ...args) {
        // The host can remove two entries for the width and height sockets
        // before onConfigure sees the array.
        const values = readPositionalWidgets(info);
        if (values) positional.set(this, values);
        try {
          return originalConfigureNode.call(this, info, ...args);
        } finally {
          positional.delete(this);
        }
      };
    }

    // Every native widget is hidden — the Vue panel renders all of them,
    // including the three text fields, whose values reach `execute()` through
    // the hidden widgets (createSyncedNodeState mirrors the panel onto them).
    // The text fields' *sockets* are put back by exposeWidgetInputSockets().
    const allWidgetNames = [
      "prompt", "negative_prompt", "custom_style",
      "agent", "agent_focus", "model_type", "detail_level", "language",
      "prompt_mode", "response_format",
      "video_duration", "video_aspect", "video_sound", "video_camera",
      "photo_style", "nsfw_photo_style", "art_style", "nsfw_art_style",
      "seed", "control_after_generate", "scene_map", "scene_map_enabled", "creative_freedom"
    ];

    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);
      const node = this as LGraphNode & { _filScannerSeedState?: unknown };

      const initialValues: Record<string, unknown> = {};
      const initialNodeState: Record<string, unknown> = {};
      for (const name of allWidgetNames) {
        const w = findFilWidget(node, name);
        if (!w) continue;
        const isNum = name === "seed" || name === "video_duration";
        const isToggle = name === "scene_map_enabled";
        const fallback = isNum ? (name === "video_duration" ? 0 : -1) : isToggle ? false : "";
        const value = sanitizeWidgetValue(w, isNum ? "number" : isToggle ? "boolean" : "string", fallback);
        initialValues[name] = value;
        initialNodeState[name] = value;
        hideWidget(w);
      }
      initialNodeState.seed_mode = "random";
      const seedWidget = findFilWidget(node, "seed");
      if (seedWidget && Number(seedWidget.value) < 0) {
        seedWidget.value = initialNodeState.seed = Math.max(0, randomSeed(seedWidget));
      }

      // Also ensure any remaining native widgets are hidden to prevent canvas overlap
      hideNativeWidgets(node);

      const state = {
        nodeState: createSyncedNodeState(node, initialNodeState),
        initialValues,
        ui: {},
        lastRunSeed: null,
      };
      Object.defineProperty(state, "node", { value: node, enumerable: false, configurable: true });
      // Keep the last result out of both fil_state and the DOM widget's serialized value.
      Object.defineProperty(state, "promptWarnings", { value: [], writable: true, configurable: true });
      node._filScannerSeedState = state;
      // `widgets_values` is not a safe channel for this node — see
      // nodes2/statePersistence.ts for what mangles it and why.
      installFilStatePersistence(node, state);

      exposeWidgetInputSockets(node, SCANNER_TEXT_INPUTS);
      // `growable`: the panel's prompt fields absorb whatever height the user
      // drags past the content (see OpticScanner.vue's `.is-growable` rows).
      addFilDomWidget(node, VIEW_WIDGET, OpticScannerVue, { state, height: 580, growable: true });
      return result;
    };

    const originalConfigure = p.onConfigure;
    p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalConfigure?.apply(this, args);
      const node = this as LGraphNode & {
        _filScannerSeedState?: ScannerState;
      };
      const state = node._filScannerSeedState;
      if (!state) return result;
      // With `fil_state` present, the values read here are thrown away by
      // restoreFilState() below, and a shifted positional array is the very
      // thing `fil_state` exists to survive — so warning about it would fire on
      // every load of a perfectly good workflow. Without the key, the values
      // below are all there is, and a bad one is worth saying out loud.
      const hasFilState = Boolean((args[0] as Record<string, unknown> | undefined)?.[FIL_STATE_KEY]);
      const oldValues = positional.get(this);
      const panel = reactive(state);
      panel.promptWarnings = [];
      for (const name of allWidgetNames) {
        const w = findFilWidget(node, name);
        if (!w) continue;
        const isNum = name === "seed" || name === "video_duration";
        const isToggle = name === "scene_map_enabled";
        const fallback = isNum ? (name === "video_duration" ? 0 : -1) : isToggle ? false : "";
        // Previously the DOM widget's blob occupied the new combo's position.
        panel.nodeState[name] = oldValues?.[name] ?? (name === "creative_freedom" ? "Auto" : name === "scene_map" ? "" :
          sanitizeWidgetValue(w, isNum ? "number" : isToggle ? "boolean" : "string", fallback, hasFilState));
        hideWidget(w);
      }
      // The widget values read above are the fallback for workflows saved
      // before `fil_state` existed. When the key is there it wins: the
      // positional array it is there to replace can arrive shifted, and a
      // shifted value has already landed on every widget by this point.
      restoreFilState(state, args[0]);
      if (panel.nodeState.prompt_mode === "Scene Map") {
        panel.nodeState.prompt_mode = "Auto";
        panel.nodeState.scene_map_enabled = true;
      }
      hideNativeWidgets(node);
      // A loaded workflow replaces `node.inputs` with its own saved array, so
      // the `alwaysVisible` flags set at creation are gone by now.
      exposeWidgetInputSockets(node, SCANNER_TEXT_INPUTS);
      return result;
    };

    const originalExecuted = p.onExecuted;
    p.onExecuted = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalExecuted?.apply(this, args);
      const output = args[0] as { fil_scanner?: { seed?: number; prompt_warnings?: PromptWarning[]; scene_request?: string; scene_map?: string; scene_fragments?: unknown[][]; scene_agent?: string; scene_focus?: string }[] };
      const { prompt_warnings, ...entry } = output?.fil_scanner?.[0] ?? {};
      const node = this as LGraphNode & {
        _filScannerSeedState?: ScannerState;
      };
      const state = node._filScannerSeedState;
      if (!state) return result;
      const panel = reactive(state);
      panel.promptWarnings = Array.isArray(prompt_warnings) ? prompt_warnings.filter(w =>
        typeof w?.code === "string" && typeof w.detail === "string" && Number.isSafeInteger(w.frame) && w.frame > 0
      ) : [];
      if (typeof entry.seed === "number" && Number.isSafeInteger(entry.seed)) {
        panel.lastRunSeed = entry.seed >= 0 ? entry.seed : null;
      }
      if (typeof entry.scene_map === "string" && Array.isArray(entry.scene_fragments)
        && state.nodeState.scene_map_enabled === true && (state.nodeState.scene_map ?? "") === entry.scene_request) {
        panel.nodeState.scene_map = entry.scene_map;
        panel.ui.sceneMapPreview = entry;
      }
      return result;
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };

    // Connecting or cutting a wire changes nothing in the panel's DOM, so the
    // observers in `useWidgetSockets` cannot see it. This bumps the counter they
    // watch (and re-exposes the sockets a re-connect may have hidden), which is
    // what replaced the panel's own 300ms poll.
    installWidgetSocketSync(p, SCANNER_TEXT_INPUTS, "_filScannerSeedState");

    // Apply visual effects (Connection FX, Adaptive Title Color)
    applyFxComposables(nodeType as { prototype?: unknown });
  },
};
