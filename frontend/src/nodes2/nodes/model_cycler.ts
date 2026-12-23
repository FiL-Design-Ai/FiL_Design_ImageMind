import { defineAsyncComponent } from "vue";
import type { ComfyNodeData, LGraphNode, LGraphNodeType } from "@/types/comfy";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { createSyncedNodeState, findFilWidget, hideNativeWidget } from "@/nodes2/util";
import { applyFxComposables } from "@/nodes2/applyFxComposables";
import { readCyclerRun, type CyclerRun } from "@/components/nodes/modelCycler/types";

const ModelCyclerVue = defineAsyncComponent(() => import("@/components/nodes/ModelCyclerPanel.vue"));

/**
 * The width new nodes open at, and the floor they cannot be dragged below.
 *
 * 460 rather than the LoRA Loader's 400, because this node pays for its own
 * labels: `model_name` and `clean_name` eat the right-hand column. Measured on
 * the canvas rather than guessed — the strip is the node's width less 148, and
 * the toolbar needs 284 of it, so 432 is where the block would start being
 * scaled down to fit. 460 is that floor plus a hand's width of air: the three
 * lines ride the sockets at full size, with 14px of clear space each side.
 *
 * And it has to be `minSize`. `initialWidth` was tried here first and did
 * nothing at all: `nodeStyle.ts` only ever narrows with it
 * (`size[0] > initialWidth`), while the cycler computes to ~409 — so every new
 * node still opened at 400 with the toolbar down in the panel, which is the one
 * thing the wider number was for. The e2e case "is lifted at the width new
 * nodes start at" believed it, because a playground node is handed its width
 * directly.
 */
const DESIGN_WIDTH = 460;

const nativeWidgetNames = [
  "source_mode",
  "model_list",
  "filter_pattern",
  "cycle_mode",
  "index",
  "auto_advance",
  "unload_previous",
  "free_vram",
  "skip_on_error",
  "weight_dtype",
  "reset_token",
  "batch_index",
];

// The node deliberately does NOT touch `app.queuePrompt`. An earlier draft
// wrapped it so that pressing Queue with a cycler on the canvas silently ran
// once per model — a global host patch that changed what the Queue button
// means for every other pack, and handed the user a dozen images when they
// asked for one. Running the whole list is an explicit button in the panel
// (`ModelCyclerPanel.vue` -> `queueAllModelsRun`), which passes the batch
// count to the host's own `queuePrompt` the way any caller may.

export const modelCyclerNode: NodeModule = {
  id: "FiLModelCycler",
  register(nodeType: LGraphNodeType, _nodeData: ComfyNodeData): void {
    registerStyledNode(nodeType, {
      // Width: see `DESIGN_WIDTH` above — it is the one lever that actually
      // opens a node wider. The height floor is whatever the rows need: the
      // toolbar rides the socket strip rather than costing node height, so a
      // floor of 260 was empty node under the last row.
      minSize: [DESIGN_WIDTH, 120],
      family: "tool",
      description: "Automatically cycles through diffusion models or checkpoints.",
      // No badge: it said "CYCLER" beside a title that already says it.
    });

    const proto = nodeType as {
      prototype: {
        onNodeCreated?: (...a: unknown[]) => unknown;
        onConfigure?: (...a: unknown[]) => unknown;
        onRemoved?: (...a: unknown[]) => unknown;
        onExecuted?: (output: Record<string, unknown>, ...a: unknown[]) => unknown;
      };
    };
    const p = proto.prototype;

    const syncAll = (node: LGraphNode, target: Record<string, unknown>) => {
      for (const name of nativeWidgetNames) {
        const w = findFilWidget(node, name);
        if (w) target[name] = w.value;
      }
    };

    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);
      const node = this as LGraphNode & { _filCyclerState?: unknown };
      const initial: Record<string, unknown> = {};
      syncAll(node, initial);
      for (const name of nativeWidgetNames) {
        hideNativeWidget(node, name);
      }
      const nodeState = createSyncedNodeState(node, initial);
      const state = {
        nodeState,
        initialValues: { ...initial },
        ui: {},
      };
      Object.defineProperty(state, "node", { value: node, enumerable: false, configurable: true });
      node._filCyclerState = state;
      if (Array.isArray((node as { inputs?: Array<{ name?: string }> }).inputs)) {
        (node as { inputs: Array<{ name?: string }> }).inputs = (
          node as { inputs: Array<{ name?: string }> }
        ).inputs.filter((slot) => Boolean(slot && slot.name && slot.name.trim()));
      }

      addFilDomWidget(node, "fil_cycler_view", ModelCyclerVue, { state, height: 260 });
      return result;
    };

    const originalConfigure = p.onConfigure;
    p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalConfigure?.apply(this, args);
      const node = this as LGraphNode & {
        _filCyclerState?: { nodeState: Record<string, unknown>; ui: Record<string, unknown> };
      };
      if (!node._filCyclerState) return result;
      syncAll(node, node._filCyclerState.nodeState);
      const restore = node._filCyclerState.ui.onCyclerPreferencesRestored;
      if (typeof restore === "function") restore();
      return result;
    };

    // The position reported here belongs to the completed run.
    const originalExecuted = p.onExecuted;
    p.onExecuted = function (this: LGraphNode, output: Record<string, unknown>, ...args: unknown[]) {
      const result = originalExecuted?.apply(this, [output, ...args]);
      const run = readCyclerRun(Array.isArray(output?.fil_cycler) ? output.fil_cycler[0] : null);
      if (run) {
        const node = this as LGraphNode & {
          _filCyclerLastRun?: CyclerRun;
          _filCyclerLastRunSource?: string;
          _filCyclerState?: { ui: Record<string, unknown> };
        };
        // Keep the result available across panel mounts.
        node._filCyclerLastRun = run;
        const source = run.source_mode ?? findFilWidget(node, "source_mode")?.value;
        node._filCyclerLastRunSource = typeof source === "string" ? source : undefined;
        const announce = node._filCyclerState?.ui?.onCycleRun;
        if (typeof announce === "function") (announce as (r: CyclerRun) => void)(run);
      }
      return result;
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };

    applyFxComposables(nodeType as { prototype?: unknown });
  },
};
