import { defineAsyncComponent, reactive, toRaw } from "vue";
import type { ImageDescriptor } from "@/api/client";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import type { FilNodeState } from "@/nodes2/filState";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { isPauseControl } from "@/nodes2/pauseWorkflow";
import { createSyncedNodeState, hideNativeWidget } from "@/nodes2/util";
import { queueingPrompt } from "@/nodes2/wireless/promptBridge";
import type { ComfyApp, ComfyLikeWidget, LGraphLike, LGraphNode } from "@/types/comfy";

const PausePanel = defineAsyncComponent(() => import("@/components/nodes/PausePanel.vue"));

export interface PausePreview {
  images: ImageDescriptor[];
  latent_shape: number[];
  node_id: string;
  status: "paused" | "passed" | "continued";
  token?: string;
}

export interface PauseState extends FilNodeState {
  runtime: {
    preview?: PausePreview;
    queue(action: string): Promise<void>;
  };
}

const runtimeByNode = new WeakMap<LGraphNode, PauseState["runtime"]>();

function removeControlSockets(node: LGraphNode): void {
  // Some frontend versions add a COMBO slot even when it is socketless.
  for (let i = (node.inputs?.length ?? 0) - 1; i >= 0; i--) {
    if (isPauseControl(node.inputs?.[i]?.name)) node.removeInput?.(i);
  }
}

function updatePauseOutput(node: LGraphNode, message: unknown): void {
  const runtime = runtimeByNode.get(toRaw(node));
  const preview = (message as { fil_pause?: PausePreview[] } | null)?.fil_pause?.[0];
  if (runtime && preview) runtime.preview = preview;
}

export function restorePauseOutputs(graph: LGraphLike, outputs: Record<string, unknown>): void {
  for (const [locator, output] of Object.entries(outputs)) {
    if (!(output as { fil_pause?: unknown } | null)?.fil_pause) continue;
    const split = locator.lastIndexOf(":");
    const owner = split < 0 ? graph : graph.subgraphs?.get(locator.slice(0, split));
    const node = owner?.getNodeById?.(locator.slice(split + 1));
    if (node) updatePauseOutput(node, output);
  }
}

export const pauseNode: NodeModule = {
  id: "FiLPause",
  register(nodeType) {
    registerStyledNode(nodeType, { minSize: [330, 220], initialWidth: 350, family: "tool" });

    const p = nodeType.prototype;
    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);
      removeControlSockets(this);
      const mode = hideNativeWidget(this, "mode");
      if (mode?.options) mode.options.socketless = true;
      const action = hideNativeWidget(this, "action") as
        | (ComfyLikeWidget & { serializeValue?: (node: { id?: string | number }) => string })
        | undefined;
      let pending = "";
      let targetId: string | undefined;
      if (action) {
        action.pixSweepable = false;
        // The workflow retains an empty widget value. Only a queued prompt
        // can carry a one-shot action, and it belongs to this node instance.
        action.serializeValue = (node) => {
          if (!queueingPrompt() || (targetId && targetId !== String(node.id))) return "";
          const value = pending;
          pending = "";
          return value;
        };
      }

      const runtime = reactive<PauseState["runtime"]>({
        async queue(value) {
          const app = window.app as Pick<ComfyApp, "queuePrompt">;
          if (!action || !app?.queuePrompt) throw new Error("Queue unavailable");
          pending = value;
          targetId = runtime.preview?.node_id;
          try {
            const queued = await app.queuePrompt(0, 1);
            if (queued === false || pending) throw new Error("Pause action was not sent");
          } finally {
            pending = "";
            targetId = undefined;
          }
        },
      });
      runtimeByNode.set(toRaw(this), runtime);
      const initialValues = { mode: mode?.value === "pass" ? "pass" : "pause" };
      const state: PauseState = {
        nodeState: createSyncedNodeState(this, { ...initialValues }),
        initialValues,
        ui: {},
        runtime,
      };
      Object.defineProperty(state, "runtime", { enumerable: false, writable: false });
      addFilDomWidget(this, "fil_pause_panel", PausePanel, { state, height: 180, growable: true });
      return result;
    };

    const originalExecuted = p.onExecuted;
    p.onExecuted = function (this: LGraphNode, message: unknown, ...args: unknown[]) {
      const result = originalExecuted?.apply(this, [message, ...args]);
      updatePauseOutput(this, message);
      return result;
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      runtimeByNode.delete(toRaw(this));
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };
  },
};
