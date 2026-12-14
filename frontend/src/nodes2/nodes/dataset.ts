import { inputLinkId } from "@/nodes2/graphAccess";
import { defineAsyncComponent, reactive, toRaw } from "vue";
import type { ComfyApp, ComfyNodeData, LGraphLike, LGraphNode, LGraphNodeType } from "@/types/comfy";
import type { FilNodeState } from "@/nodes2/filState";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { type ComfyLikeWidget, createSyncedNodeState, findFilWidget, hideWidget, sanitizeWidgetValue } from "@/nodes2/util";
import { exposeWidgetInputSockets, installWidgetSocketSync, readLinkedInputs } from "@/nodes2/widgetInputSockets";
import { applyFxComposables } from "@/nodes2/applyFxComposables";

const DatasetForgeVue = defineAsyncComponent(() => import("@/components/nodes/DatasetForge.vue"));

/**
 * Widgets that may also be driven from the graph. The Vue panel hides the
 * native widget, which hides its input slot with it — `exposeWidgetInputSockets`
 * gives the slot a row and a visible dot back.
 */
export const DATASET_SOCKET_INPUTS = ["dataset_name", "trigger_word", "class_token", "captions", "caption_instruction", "dont_caption", "seed", "repeats"];

/** Name of the DOM widget carrying the Vue panel. */
const VIEW_WIDGET = "fil_dataset_forge_view";

type DatasetAction = "check" | "save";

export type DatasetResult =
  | { status: "error"; message: string }
  | {
    status: "checked" | "saved";
    frames: number;
    total: number;
    sizes: string[];
    path: string;
    source: "auto" | "manual" | "trigger";
    write_mode: "append" | "overwrite";
    upscaled: number;
    missing_captions: number;
    manual_count: number;
    manual_deferred: boolean;
    removed: number;
  };

export interface DatasetState extends FilNodeState {
  runtime?: {
    backendReady?: boolean;
    action?: DatasetAction;
    result?: DatasetResult;
    resultKey?: string;
    issue?: "queue" | "execution" | "cancelled" | "inputs" | "linked_mode";
    queue(action: DatasetAction): Promise<void>;
  };
}

export function datasetSettingsKey(state: FilNodeState): string {
  const settings = { ...state.nodeState };
  delete settings.dry_run;
  const node = toRaw(state.node) as (LGraphNode & { getInputNode?(slot: number): LGraphNode | null }) | undefined;
  const upstream = node?.inputs?.map((_, slot) => {
    const id = inputLinkId(node, slot);
    if (id == null) return null;
    const source = node.getInputNode?.(slot);
    return [id, source?.widgets?.map(widget => {
      const { name, value } = widget as ComfyLikeWidget;
      return ["string", "number", "boolean"].includes(typeof value) ? [name, value] : null;
    })];
  });
  return JSON.stringify([settings, state.ui.linkVersion, upstream]);
}

function findGraphPath(graph: LGraphLike | undefined, target: LGraphLike): string[] | undefined {
  if (graph === target) return [];
  for (const node of graph?._nodes ?? []) {
    const subgraph = node.subgraph as LGraphLike | undefined;
    if (!subgraph || node.id == null) continue;
    const path = findGraphPath(subgraph, target);
    if (path) return [String(node.id), ...path];
  }
  return undefined;
}

// Defaults mirror node_dataset.py's define_schema() — kept here so a
// corrupted/legacy saved value self-heals via sanitizeWidgetValue() instead
// of reaching execute() as the wrong JS type.
const STRING_DEFAULTS: Record<string, string> = {
  dataset_name: "my_lora", trigger_word: "", class_token: "",
  base_resolution: "1024", layout: "kohya", caption_mode: "natural", crop_mode: "center",
  write_mode: "append", caption_language: "en", captions: "", dont_caption: "",
  caption_instruction: "", caption_extension: ".txt", image_format: "png", caption_source: "legacy",
};
const NUMBER_DEFAULTS: Record<string, number> = {
  repeats: 10, caption_max_words: 60, bucket_step: 64, jpg_quality: 95, seed: -1,
};
const BOOLEAN_DEFAULTS: Record<string, boolean> = { dry_run: false };

function hideNativeWidgets(node: { widgets?: unknown[] }): void {
  for (const w of ((node.widgets || []) as ComfyLikeWidget[])) {
    if (w.name === VIEW_WIDGET) continue;
    hideWidget(w);
  }
}

/**
 * Core attaches a `control_after_generate` companion to any INT widget named
 * `seed`, and it defaults to "randomize" — which re-rolled the caption seed
 * after every queue, so the field the tooltip calls "a fixed value makes
 * captions reproducible" was doing the exact opposite. Unlike Scanner/Seed
 * this panel exposes no random/fixed pill: `seed = -1` already means "let the
 * provider pick", so anything the user types is meant to stay put.
 */
function pinSeedControl(node: LGraphNode): void {
  const ctrl = findFilWidget(node, "control_after_generate");
  if (ctrl) ctrl.value = "fixed";
}

function syncFromWidgets(nodeState: Record<string, unknown>, node: LGraphNode): void {
  for (const [name, fallback] of Object.entries(STRING_DEFAULTS)) {
    nodeState[name] = sanitizeWidgetValue(findFilWidget(node, name), "string", fallback, name === "caption_source");
  }
  for (const [name, fallback] of Object.entries(NUMBER_DEFAULTS)) {
    nodeState[name] = sanitizeWidgetValue(findFilWidget(node, name), "number", fallback);
  }
  for (const [name, fallback] of Object.entries(BOOLEAN_DEFAULTS)) {
    nodeState[name] = sanitizeWidgetValue(findFilWidget(node, name), "boolean", fallback);
  }
}

export const datasetForgeNode: NodeModule = {
  id: "FiLDatasetForge",
  register(nodeType: LGraphNodeType, _nodeData: ComfyNodeData): void {
    registerStyledNode(nodeType, {
      minSize: [350, 300],
      initialWidth: 410,
      family: "llm",
      description:
        "Checks an image batch or list and saves a bucketed LoRA dataset with captions.",
      badges: [{ text: "dataset", color: "#c98bf3", text_color: "#1a1a1a" }],
    });

    const proto = nodeType as {
      prototype: {
        onNodeCreated?: (...a: unknown[]) => unknown;
        onConfigure?: (...a: unknown[]) => unknown;
        onExecuted?: (output: { fil_dataset?: DatasetResult[] }, ...a: unknown[]) => unknown;
        onRemoved?: (...a: unknown[]) => unknown;
      };
    };
    const p = proto.prototype;
    const states = new WeakMap<LGraphNode, {
      state: DatasetState;
      events: AbortController;
      submittedKey?: string;
      target?: string;
    }>();

    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);

      const initialNodeState: Record<string, unknown> = {};
      syncFromWidgets(initialNodeState, this);
      pinSeedControl(this);
      hideNativeWidgets(this);

      const state: DatasetState = {
        nodeState: createSyncedNodeState(this, initialNodeState),
        initialValues: { ...initialNodeState },
        ui: {},
      };
      Object.defineProperty(state, "node", { value: this, enumerable: false, configurable: true });
      const entry: NonNullable<ReturnType<typeof states.get>> = { state, events: new AbortController() };
      const runtime = reactive<NonNullable<DatasetState["runtime"]>>({
        backendReady: Boolean(findFilWidget(this, "caption_source")),
        queue: async (action) => {
          if (runtime.action || !runtime.backendReady) return;
          const app = window.app as ComfyApp & { rootGraph?: LGraphLike; processingQueue?: boolean };
          const path = this.graph && findGraphPath(app?.rootGraph ?? app?.graph as LGraphLike, this.graph);
          if (!app?.queuePrompt || app.processingQueue || !path || this.id == null) {
            runtime.issue = "queue";
            return;
          }
          if (readLinkedInputs(this, ["dry_run"]).dry_run) {
            runtime.issue = "linked_mode";
            return;
          }
          const settingsKey = datasetSettingsKey(state);
          if (action === "save" && (runtime.result?.status !== "checked" || runtime.resultKey !== settingsKey)) {
            runtime.result = undefined;
            runtime.issue = "inputs";
            return;
          }
          runtime.issue = undefined;
          runtime.result = undefined;
          runtime.action = action;
          entry.submittedKey = settingsKey;
          entry.target = [...path, String(this.id)].join(":");
          const runMode = state.nodeState.dry_run;
          state.nodeState.dry_run = action === "check";
          try {
            if (await app.queuePrompt(0, 1, [entry.target]) === false) throw new Error("Queue rejected");
          } catch {
            runtime.action = undefined;
            runtime.issue = "queue";
            entry.submittedKey = undefined;
          } finally {
            if (state.nodeState.dry_run === (action === "check")) state.nodeState.dry_run = runMode;
          }
        },
      });
      Object.defineProperty(state, "runtime", { value: runtime, enumerable: false });
      this._filDatasetForgeState = state;
      states.set(this, entry);

      const api = (window.app as ComfyApp | undefined)?.api as EventTarget | undefined;
      const options = { signal: entry.events.signal };
      api?.addEventListener("execution_error", (event) => {
        const detail = (event as CustomEvent<{ node_id?: string; current_outputs?: string[] }>).detail;
        if (runtime.action && (detail?.node_id === entry.target || detail?.current_outputs?.includes(entry.target!))) {
          runtime.action = undefined;
          runtime.issue = "execution";
          entry.submittedKey = undefined;
        }
      }, options);
      api?.addEventListener("execution_interrupted", () => {
        if (runtime.action) {
          runtime.action = undefined;
          runtime.issue = "cancelled";
          entry.submittedKey = undefined;
        }
      }, options);

      addFilDomWidget(this, VIEW_WIDGET, DatasetForgeVue, { state, height: 240 });
      exposeWidgetInputSockets(this, DATASET_SOCKET_INPUTS);
      return result;
    };

    // A loaded workflow's saved widgets_values can override the sanitized
    // defaults after onNodeCreated — re-sanitize on configure, same as every
    // other Vue-panel node in this pack.
    const originalConfigure = p.onConfigure;
    p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalConfigure?.apply(this, args);
      const state = states.get(this)?.state;
      if (!state) return result;
      syncFromWidgets(state.nodeState, this);
      pinSeedControl(this);
      hideNativeWidgets(this);
      exposeWidgetInputSockets(this, DATASET_SOCKET_INPUTS);
      return result;
    };

    const originalExecuted = p.onExecuted;
    p.onExecuted = function (this: LGraphNode, output: { fil_dataset?: DatasetResult[] }, ...args: unknown[]) {
      const result = originalExecuted?.apply(this, [output, ...args]);
      const entry = states.get(this);
      const summary = output?.fil_dataset?.[0];
      if (entry?.state.runtime && summary) {
        const runtime = entry.state.runtime;
        runtime.result = summary;
        runtime.resultKey = entry.submittedKey ?? datasetSettingsKey(entry.state);
        runtime.action = undefined;
        runtime.issue = undefined;
        entry.submittedKey = undefined;
      }
      return result;
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      states.get(this)?.events.abort();
      states.delete(this);
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };

    installWidgetSocketSync(p, DATASET_SOCKET_INPUTS, "_filDatasetForgeState");
    applyFxComposables(nodeType as { prototype?: unknown });
  },
};
