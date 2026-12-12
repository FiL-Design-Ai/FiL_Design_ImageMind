import { defineAsyncComponent } from "vue";
import type { ComfyNodeData, LGraphNode, LGraphNodeType } from "@/types/comfy";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { createSyncedNodeState, findFilWidget, hideNativeWidget, sanitizeWidgetValue } from "@/nodes2/util";
import { exposeWidgetInputSockets, installWidgetSocketSync } from "@/nodes2/widgetInputSockets";
import { applyFxComposables } from "@/nodes2/applyFxComposables";
import { FIL_STATE_KEY, installFilStatePersistence, restoreFilState, type PersistedPanelState } from "@/nodes2/statePersistence";

const TwoStageSamplerPanel = defineAsyncComponent(() => import("@/components/nodes/TwoStageSamplerPanel.vue"));

/** Every data widget is wireable. After generate is the stock seed-cycle control,
 * not a prompt input, but include it in case the host exposes a widget slot. */
export const TWO_STAGE_SOCKET_INPUTS = [
  "seed", "control_after_generate", "handoff_percent",
  "stage1_steps", "stage1_cfg", "stage1_sampler_name", "stage1_scheduler",
  "stage2_steps", "stage2_cfg", "stage2_sampler_name", "stage2_scheduler",
  "final_width", "final_height", "upscale_method", "zero_negative_stage2", "preview_method", "settings_mode", "auto_profile",
];

const numericDefaults: Record<string, number> = {
  seed: 0,
  handoff_percent: 16.67,
  stage1_steps: 52,
  stage1_cfg: 4.0,
  stage2_steps: 12,
  stage2_cfg: 1.0,
  final_width: 0,
  final_height: 0,
};

const booleanDefaults: Record<string, boolean> = {
  zero_negative_stage2: false,
};

const stringDefaults: Record<string, string> = {
  control_after_generate: "randomize",
  stage1_sampler_name: "euler",
  stage1_scheduler: "simple",
  stage2_sampler_name: "euler",
  stage2_scheduler: "simple",
  upscale_method: "bislerp",
  preview_method: "auto",
  settings_mode: "manual",
  auto_profile: "maximum_detail",
};

const hiddenWidgets = [
  ...Object.keys(numericDefaults),
  ...Object.keys(booleanDefaults),
  ...Object.keys(stringDefaults),
];

export const twoStageSamplerNode: NodeModule = {
  id: "FiLTwoStageSampler",
  register(nodeType: LGraphNodeType, _nodeData: ComfyNodeData): void {
    registerStyledNode(nodeType, {
      minSize: [320, 260],
      initialWidth: 320,
      family: "sampling",
      description: "RAW base sampling, Turbo/refine handoff, optional latent upscale and decoded image output.",
      badges: [{ text: "two-stage", color: "#7aa2f7", text_color: "#0b0e14" }],
    });

    const proto = nodeType as {
      prototype: {
        onNodeCreated?: (...args: unknown[]) => unknown;
        onConfigure?: (...args: unknown[]) => unknown;
        onRemoved?: (...args: unknown[]) => unknown;
      };
    };
    const p = proto.prototype;

    const syncAll = (node: LGraphNode, target: Record<string, unknown>, quiet = false) => {
      for (const [name, fallback] of Object.entries(numericDefaults)) {
        target[name] = sanitizeWidgetValue(findFilWidget(node, name), "number", fallback, quiet);
      }
      for (const [name, fallback] of Object.entries(booleanDefaults)) {
        target[name] = sanitizeWidgetValue(findFilWidget(node, name), "boolean", fallback, quiet);
      }
      for (const [name, fallback] of Object.entries(stringDefaults)) {
        target[name] = sanitizeWidgetValue(findFilWidget(node, name), "string", fallback, quiet);
      }
    };

    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);
      const node = this as LGraphNode & { _filTwoStageSamplerState?: unknown };
      const initial: Record<string, unknown> = {};
      syncAll(node, initial);
      for (const name of hiddenWidgets) hideNativeWidget(node, name);

      const state = {
        nodeState: createSyncedNodeState(node, initial),
        initialValues: { ...initial },
        ui: {},
      };
      Object.defineProperty(state, "node", { value: node, enumerable: false, configurable: true });
      node._filTwoStageSamplerState = state;
      installFilStatePersistence(node, state);
      addFilDomWidget(node, "fil_two_stage_sampler_view", TwoStageSamplerPanel, { state, height: 340, growable: true });
      exposeWidgetInputSockets(this, TWO_STAGE_SOCKET_INPUTS);
      return result;
    };

    const originalConfigure = p.onConfigure;
    p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalConfigure?.apply(this, args);
      const node = this as LGraphNode & { _filTwoStageSamplerState?: PersistedPanelState };
      const state = node._filTwoStageSamplerState;
      if (!state) return result;
      const hasFilState = Boolean((args[0] as Record<string, unknown> | undefined)?.[FIL_STATE_KEY]);
      syncAll(node, state.nodeState, hasFilState);
      restoreFilState(state, args[0]);
      exposeWidgetInputSockets(this, TWO_STAGE_SOCKET_INPUTS);
      return result;
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };

    installWidgetSocketSync(p, TWO_STAGE_SOCKET_INPUTS, "_filTwoStageSamplerState");
    applyFxComposables(nodeType as { prototype?: unknown });
  },
};
