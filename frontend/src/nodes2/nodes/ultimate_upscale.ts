import { defineAsyncComponent } from "vue";
import type { ComfyNodeData, LGraphNode, LGraphNodeType } from "@/types/comfy";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { createSyncedNodeState, findFilWidget, hideNativeWidget, sanitizeWidgetValue } from "@/nodes2/util";
import { exposeWidgetInputSockets, installWidgetSocketSync } from "@/nodes2/widgetInputSockets";
import { applyFxComposables } from "@/nodes2/applyFxComposables";
import { FIL_STATE_KEY, installFilStatePersistence, restoreFilState, type PersistedPanelState } from "@/nodes2/statePersistence";

const UltimateUpscaleVue = defineAsyncComponent(() => import("@/components/nodes/UltimateUpscalePanel.vue"));

export const ULTIMATE_UPSCALE_SOCKET_INPUTS = [
  "scale_by",
  "denoise",
  "seed",
  "steps",
  "cfg",
  "refine_strength",
];

const numericDefaults: Record<string, number> = {
  scale_by: 2.0,
  tile_size: 1024,
  overlap: 64,
  denoise: 0.35,
  steps: 20,
  cfg: 6.0,
  seed: 0,
  seam_fix_denoise: 0.20,
  seam_fix_width: 64,
  batch_size: 1,
  refine_strength: 1.0,
};

const stringDefaults: Record<string, string> = {
  sampler_name: "euler",
  scheduler: "normal",
  traversal_mode: "Linear",
  seam_fix_mode: "None",
};

const HIDE = [
  ...Object.keys(numericDefaults),
  ...Object.keys(stringDefaults),
  "control_after_generate",
];

export const ultimateUpscaleNode: NodeModule = {
  id: "FiLUltimateUpscale",
  register(nodeType: LGraphNodeType, _nodeData: ComfyNodeData): void {
    registerStyledNode(nodeType, {
      minSize: [370, 430],
      initialWidth: 380,
      family: "image",
      description: "Pixel upscale with optional masked tile refinement and seam repair. Protected areas retain the pixel-upscale base.",
      badges: [{ text: "upscale", color: "#f59e0b", text_color: "#000" }],
    });

    const proto = nodeType as {
      prototype: {
        onNodeCreated?: (...a: unknown[]) => unknown;
        onConfigure?: (...a: unknown[]) => unknown;
        onRemoved?: (...a: unknown[]) => unknown;
      };
    };
    const p = proto.prototype;

    const syncAll = (node: LGraphNode, target: Record<string, unknown>, quiet = false) => {
      for (const name of Object.keys(numericDefaults)) {
        target[name] = sanitizeWidgetValue(findFilWidget(node, name), "number", numericDefaults[name], quiet);
      }
      for (const name of Object.keys(stringDefaults)) {
        target[name] = sanitizeWidgetValue(findFilWidget(node, name), "string", stringDefaults[name], quiet);
      }
    };

    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);
      const node = this as LGraphNode & { _filUltimateUpscaleState?: unknown };
      const initial: Record<string, unknown> = {};
      syncAll(node, initial);
      for (const name of HIDE) {
        hideNativeWidget(node, name);
      }
      const state = {
        nodeState: createSyncedNodeState(node, initial),
        initialValues: { ...initial },
        ui: {},
      };
      Object.defineProperty(state, "node", { value: node, enumerable: false, configurable: true });
      node._filUltimateUpscaleState = state;

      installFilStatePersistence(node, state);
      addFilDomWidget(node, "fil_ultimate_upscale_view", UltimateUpscaleVue, { state, height: 440 });
      exposeWidgetInputSockets(this, ULTIMATE_UPSCALE_SOCKET_INPUTS);
      return result;
    };

    const originalConfigure = p.onConfigure;
    p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalConfigure?.apply(this, args);
      const node = this as LGraphNode & { _filUltimateUpscaleState?: PersistedPanelState };
      const state = node._filUltimateUpscaleState;
      if (!state) return result;
      const hasFilState = Boolean((args[0] as Record<string, unknown> | undefined)?.[FIL_STATE_KEY]);
      syncAll(node, state.nodeState, hasFilState);
      restoreFilState(state, args[0]);
      exposeWidgetInputSockets(this, ULTIMATE_UPSCALE_SOCKET_INPUTS);
      return result;
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };

    installWidgetSocketSync(p, ULTIMATE_UPSCALE_SOCKET_INPUTS, "_filUltimateUpscaleState");
    applyFxComposables(nodeType as { prototype?: unknown });
  },
};
