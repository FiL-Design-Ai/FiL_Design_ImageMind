import { defineAsyncComponent } from "vue";
import { NODE_CONTRACTS } from "@/api/contracts";
import { addFilDomWidget, unmountAllFilWidgets, type FilWidgetController } from "@/nodes2/domWidgetHost";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { createSyncedNodeState, findFilWidget, hideNativeWidget } from "@/nodes2/util";
import type { LGraphNode } from "@/types/comfy";

const panel = defineAsyncComponent(() => import("@/components/nodes/ModelResolution.vue"));
const contract = NODE_CONTRACTS.FiLModelResolution;

interface ResolutionState {
  nodeState: Record<string, unknown>;
  ui: { vertical?: boolean; manual?: boolean };
}

interface ResolutionNode extends LGraphNode {
  resolutionPanel?: FilWidgetController<ResolutionState> | null;
}

export const modelResolutionNode: NodeModule = {
  id: "FiLModelResolution",
  register(nodeType) {
    registerStyledNode(nodeType, {
      minSize: contract.min_size ?? [284, 380],
      initialWidth: 306,
      description: contract.description ?? "",
      family: "image",
      badges: [{ text: "latent", color: "#f59e0b", text_color: "#000" }],
    });

    const proto = nodeType.prototype;
    const { onNodeCreated, onConfigure, onRemoved } = proto;
    proto.onNodeCreated = function (this: ResolutionNode, ...args: unknown[]) {
      const result = onNodeCreated?.apply(this, args);
      const initial: Record<string, unknown> = {};
      for (const spec of contract.inputs.required) {
        initial[spec.name] = hideNativeWidget(this, spec.name)?.value ?? spec.default;
      }

      const state: ResolutionState = { nodeState: createSyncedNodeState(this, initial), ui: {} };
      // Only UI mode lives in the DOM widget. Native widget values are authoritative on reload.
      Object.defineProperty(state, "nodeState", { enumerable: false });
      this.resolutionPanel = addFilDomWidget(this, "fil_model_resolution_view", panel, { state, height: 328 });
      return result;
    };

    proto.onConfigure = function (this: ResolutionNode, ...args: unknown[]) {
      const result = onConfigure?.apply(this, args);
      const state = this.resolutionPanel?.state.nodeState;
      if (state) {
        for (const spec of contract.inputs.required) {
          state[spec.name] = findFilWidget(this, spec.name)?.value ?? spec.default;
        }
      }
      return result;
    };

    proto.onRemoved = function (this: ResolutionNode, ...args: unknown[]) {
      unmountAllFilWidgets(this);
      return onRemoved?.apply(this, args);
    };
  },
};
