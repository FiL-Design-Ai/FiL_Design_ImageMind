import { graphLink, inputConnected, inputLinkId, outputLinkIds } from "@/nodes2/graphAccess";
import { defineAsyncComponent, toRaw } from "vue";
import type { ComfyApp, ComfyNodeData, LGraphLike, LGraphLink, LGraphNode, LGraphNodeType, LGraphSlot } from "@/types/comfy";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { createSyncedNodeState, findFilWidget, hideNativeWidget, sanitizeWidgetValue } from "@/nodes2/util";
import { exposeWidgetInputSockets, installWidgetSocketSync } from "@/nodes2/widgetInputSockets";
import { applyFxComposables } from "@/nodes2/applyFxComposables";

import { typeColor } from "@/nodes2/wireless/channelColor";
import { FIL_SLOT_COLORS } from "@/nodes2/slotTypeColors";

const ShowAnyVue = defineAsyncComponent(() => import("@/components/nodes/ShowAnyPanel.vue"));

export const SHOW_ANY_SOCKET_INPUTS = ["source", "text"];

type ShowAnyNode = LGraphNode & {
  _filShowAnyState?: { ui: Record<string, unknown> };
  imgs?: unknown[];
};

const CORE_TYPE_COLORS: Readonly<Record<string, string>> = {
  IMAGE: "#64B5F6",
  LATENT: "#FF9CF9",
  MODEL: "#B39DDB",
  CLIP: "#FFD500",
  VAE: "#FF6E6E",
  CONDITIONING: "#FFA931",
  MASK: "#FFFFFF",
  CONTROL_NET: "#A78BFA",
  STRING: "#6EE7B7",
  INT: "#4ADE80",
  FLOAT: "#FACC15",
  BOOLEAN: "#A78BFA",
  AUDIO: "#FB7185",
  VIDEO: "#38BDF8",
};

export function getKnownSlotColor(type: string): string | undefined {
  if (!type || type === "*") return undefined;
  const hostColor = typeColor(type);
  if (hostColor) return hostColor;

  if (FIL_SLOT_COLORS[type]) return FIL_SLOT_COLORS[type];

  const upper = type.toUpperCase();
  return CORE_TYPE_COLORS[upper];
}

export interface ResolvedShowAnyType {
  type: string;
  color?: string;
}

export function resolveShowAnyType(node: LGraphNode): ResolvedShowAnyType {
  const inputSlot = node.inputs?.[0];
  if (!inputSlot) return { type: "*" };

  const graph = node.graph;
  const linkId = inputLinkId(node, inputSlot);

  if (linkId != null && graph) {
    let currLinkId: number | string | null = linkId;
    const visitedLinks = new Set<number | string>();
    const visitedNodes = new Set<number | string>();

    while (currLinkId != null && !visitedLinks.has(currLinkId)) {
      visitedLinks.add(currLinkId);
      const link: LGraphLink | undefined = graphLink(graph, currLinkId);
      if (!link) break;

      const originNode: LGraphNode | null | undefined =
        link.origin_id != null ? graph.getNodeById?.(link.origin_id) : undefined;
      const originSlot: LGraphSlot | undefined =
        link.origin_slot != null ? originNode?.outputs?.[link.origin_slot] : undefined;

      const rawType = String(originSlot?.type || link.type || "*").trim();
      const slotColor = originSlot?.color_on || originSlot?.color_off;

      if (rawType && rawType !== "*" && rawType !== "-1") {
        return {
          type: rawType,
          color: slotColor || getKnownSlotColor(rawType),
        };
      }

      if (originNode && originNode.id != null && !visitedNodes.has(originNode.id)) {
        visitedNodes.add(originNode.id);

        const originState = (
          originNode as LGraphNode & { _filShowAnyState?: { ui?: { data_type?: string } } }
        )._filShowAnyState;
        const originRuntimeType = originState?.ui?.data_type;
        if (originRuntimeType && originRuntimeType !== "*" && originRuntimeType !== "UNKNOWN") {
          return {
            type: originRuntimeType,
            color: getKnownSlotColor(originRuntimeType),
          };
        }

        const upstreamId = inputLinkId(originNode, 0);
        if (upstreamId != null) {
          currLinkId = upstreamId;
          continue;
        }
      }

      break;
    }
  }

  // Fallback 1: runtime data_type from executed backend
  const selfRuntimeType = (node as ShowAnyNode)._filShowAnyState?.ui.data_type;
  if (typeof selfRuntimeType === "string" && !["*", "UNKNOWN", "STANDALONE"].includes(selfRuntimeType)) {
    return {
      type: selfRuntimeType,
      color: getKnownSlotColor(selfRuntimeType),
    };
  }

  // Fallback 2: text slot wired
  const textSlot = node.inputs?.find((i) => i.name === "text");
  if (inputConnected(node, textSlot)) {
    return {
      type: "STRING",
      color: getKnownSlotColor("STRING"),
    };
  }

  return { type: "*" };
}

export function updateDynamicShowAnySocket(node: LGraphNode): void {
  if (!node.inputs?.[0] || !node.outputs?.[0]) return;
  const inputSlot = node.inputs[0];
  const outputSlot = node.outputs[0];

  const resolved = resolveShowAnyType(node);
  const detectedType = resolved.type;
  const color = resolved.color;

  const isConnected = detectedType !== "*";

  if (isConnected) {
    inputSlot.label = detectedType;
    if (color) {
      inputSlot.color_on = color;
      inputSlot.color_off = color;
    } else {
      delete inputSlot.color_on;
      delete inputSlot.color_off;
    }

    outputSlot.type = detectedType;
    outputSlot.name = detectedType;
    outputSlot.label = detectedType;
    if (color) {
      outputSlot.color_on = color;
      outputSlot.color_off = color;
    } else {
      delete outputSlot.color_on;
      delete outputSlot.color_off;
    }
  } else {
    inputSlot.label = "source";
    delete inputSlot.color_on;
    delete inputSlot.color_off;

    outputSlot.type = "*";
    outputSlot.name = "*";
    outputSlot.label = "*";
    delete outputSlot.color_on;
    delete outputSlot.color_off;
  }

  // Notify downstream ShowAny nodes if connected
  if (node.graph) {
    for (const outLinkId of outputLinkIds(node, outputSlot)) {
      const outLink = graphLink(node.graph, outLinkId);
      if (outLink?.target_id != null) {
        const targetNode = node.graph.getNodeById?.(outLink.target_id) as
          | (LGraphNode & { _filShowAnyState?: unknown })
          | undefined;
        if (targetNode && (targetNode.type === "FiLShowAny" || targetNode.comfyClass === "FiLShowAny")) {
          updateDynamicShowAnySocket(targetNode);
        }
      }
    }
  }

  node.graph?.setDirtyCanvas?.(true, true);
}

function updateShowAnyOutput(node: ShowAnyNode, message: unknown): void {
  const ui = node._filShowAnyState?.ui;
  if (!ui || !message || typeof message !== "object") return;
  const payload = message as Record<string, unknown>;
  const output = (payload.output ?? payload.ui ?? payload) as Record<string, unknown>;
  const text = Array.isArray(output.text) ? output.text[0] : output.text;
  const dataType = Array.isArray(output.data_type) ? output.data_type[0] : output.data_type;
  if (typeof dataType !== "string") return;
  ui.text = typeof text === "string" ? text : "";
  ui.data_type = dataType;
  ui.images = Array.isArray(output.images) ? output.images : [];
  updateDynamicShowAnySocket(node);
}

export function restoreShowAnyOutputs(graph: LGraphLike, outputs: Record<string, unknown>): void {
  // The host restores the owning workflow's results when its tab becomes active.
  for (const [locator, output] of Object.entries(outputs)) {
    if (!(output as { data_type?: unknown } | null)?.data_type) continue;
    const split = locator.lastIndexOf(":");
    const owner = split < 0 ? graph : graph.subgraphs?.get(locator.slice(0, split));
    const node = owner?.getNodeById?.(locator.slice(split + 1));
    if (node) updateShowAnyOutput(node, output);
  }
}

type OutputMessage = {
  prompt_id?: string;
  node?: string;
  display_node?: string;
  output?: { data_type?: unknown; fil_results?: unknown; fil_pause?: unknown; fil_dataset?: unknown };
};

type OutputOwner = { node: LGraphNode; kind: "FiLShowAny" | "FiLSaveImage" | "FiLPause" | "FiLDatasetForge" };

const promptOwners = new WeakMap<object, Map<string, OutputOwner>>();

export function rememberShowAnyPrompt(prompt: unknown, graph: LGraphLike | null): void {
  if (!graph || !prompt || typeof prompt !== "object") return;
  const output = (prompt as { output?: Record<string, { class_type?: string }> }).output;
  if (!output) return;
  const owners = new Map<string, OutputOwner>();
  for (const [executionId, entry] of Object.entries(output)) {
    const kind = entry?.class_type;
    if (kind !== "FiLShowAny" && kind !== "FiLSaveImage" && kind !== "FiLPause" && kind !== "FiLDatasetForge") continue;
    const path = executionId.split(":");
    const leaf = path.pop();
    if (!leaf) continue;
    let owner: LGraphLike | undefined = graph;
    for (const parentId of path) {
      const parent = owner?.getNodeById?.(parentId) as { subgraph?: LGraphLike } | null | undefined;
      owner = parent?.subgraph;
    }
    const node = toRaw(owner?.getNodeById?.(leaf));
    if (node) owners.set(executionId, { node, kind });
  }
  if (!owners.size) return;
  promptOwners.set(prompt, owners);
  // Newer ComfyUI versions pass a shallow copy with a pruned output map.
  // The serialized workflow object still identifies this submission.
  const workflow = (prompt as { workflow?: unknown }).workflow;
  if (workflow && typeof workflow === "object") promptOwners.set(workflow, owners);
}

export function installShowAnyEarlyResults(app: ComfyApp): void {
  const api = app.api as (NonNullable<ComfyApp["api"]> & {
    queuePrompt?: (...args: unknown[]) => Promise<{ prompt_id?: string }>;
  }) | undefined;
  const nativeQueue = api?.queuePrompt;
  if (!api?.addEventListener || !nativeQueue) return;

  // Fast jobs can emit results before the host has the queue acknowledgement.
  // Hold them only while a submission with a FiL output panel is awaiting its prompt ID.
  let awaiting = 0;
  const early = new Map<string, OutputMessage[]>();
  api.addEventListener("executed", (event) => {
    if (!awaiting) return;
    const message = (event as CustomEvent<OutputMessage>).detail;
    if (!message?.prompt_id || (!message.output?.data_type && !Array.isArray(message.output?.fil_results) && !Array.isArray(message.output?.fil_pause)
      && !Array.isArray(message.output?.fil_dataset))) return;
    const messages = early.get(message.prompt_id) ?? [];
    messages.push(message);
    early.set(message.prompt_id, messages);
  });

  api.queuePrompt = async function (...args: unknown[]) {
    const submitted = args[1];
    const workflow = (submitted as { workflow?: unknown } | null)?.workflow;
    const owners = (submitted && typeof submitted === "object" ? promptOwners.get(submitted) : undefined)
      ?? (workflow && typeof workflow === "object" ? promptOwners.get(workflow) : undefined);
    if (!owners) return nativeQueue.apply(this, args);
    awaiting++;
    try {
      const result = await nativeQueue.apply(this, args);
      if (result?.prompt_id) {
        for (const message of early.get(result.prompt_id) ?? []) {
          const owner = owners.get(String(message.display_node ?? message.node));
          const node = owner?.node;
          if (!node || node.id == null || toRaw(node.graph?.getNodeById?.(node.id)) !== node) continue;
          if (owner.kind === "FiLShowAny") updateShowAnyOutput(node, message.output);
          if ((owner.kind === "FiLSaveImage" && Array.isArray(message.output?.fil_results))
            || (owner.kind === "FiLPause" && Array.isArray(message.output?.fil_pause))
            || (owner.kind === "FiLDatasetForge" && Array.isArray(message.output?.fil_dataset))) {
            (node as LGraphNode & { onExecuted?(payload: unknown): unknown }).onExecuted?.(message.output);
          }
        }
        early.delete(result.prompt_id);
      }
      return result;
    } finally {
      if (--awaiting === 0) early.clear();
    }
  };
}

export const showAnyNode: NodeModule = {
  id: "FiLShowAny",
  register(nodeType: LGraphNodeType, _nodeData: ComfyNodeData): void {
    registerStyledNode(nodeType, {
      minSize: [260, 120],
      initialWidth: 280,
      family: "tool",
      description: "Universal data inspector & pass-through monitor.",
      badges: [{ text: "SHOW ANY", color: "#2dd4bf", text_color: "#000" }],
    });

    const proto = nodeType as {
      prototype: {
        onNodeCreated?: (...a: unknown[]) => unknown;
        onConfigure?: (...a: unknown[]) => unknown;
        onConnectionsChange?: (...a: unknown[]) => unknown;
        onExecuted?: (message: Record<string, unknown>, ...args: unknown[]) => unknown;
        onDrawBackground?: (ctx: CanvasRenderingContext2D, ...args: unknown[]) => unknown;
        onDrawForeground?: (ctx: CanvasRenderingContext2D, ...args: unknown[]) => unknown;
        onRemoved?: (...a: unknown[]) => unknown;
      };
    };
    const p = proto.prototype;

    const stringDefaults: Record<string, string> = {
      text: "",
    };

    const syncAll = (node: LGraphNode, target: Record<string, unknown>) => {
      for (const name of Object.keys(stringDefaults)) {
        target[name] = sanitizeWidgetValue(findFilWidget(node, name), "string", stringDefaults[name]);
      }
    };

    const originalCreated = p.onNodeCreated;
    p.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalCreated?.apply(this, args);
      const node = this as LGraphNode & { _filShowAnyState?: unknown };
      const initial: Record<string, unknown> = {};
      syncAll(node, initial);
      hideNativeWidget(node, "text");

      const state = {
        nodeState: createSyncedNodeState(node, initial),
        initialValues: { ...initial },
        ui: {} as Record<string, unknown>,
      };
      Object.defineProperty(state, "node", { value: node, enumerable: false, configurable: true });
      const controller = addFilDomWidget(node, "fil_show_any_view", ShowAnyVue, { state, height: 120, growable: true });
      node._filShowAnyState = controller?.state ?? state;
      exposeWidgetInputSockets(this, SHOW_ANY_SOCKET_INPUTS);
      updateDynamicShowAnySocket(this as LGraphNode);
      return result;
    };

    const originalConfigure = p.onConfigure;
    p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = originalConfigure?.apply(this, args);
      const node = this as LGraphNode & { _filShowAnyState?: { nodeState: Record<string, unknown> } };
      const state = node._filShowAnyState;
      if (!state) return result;
      syncAll(node, state.nodeState);
      exposeWidgetInputSockets(this, SHOW_ANY_SOCKET_INPUTS);
      updateDynamicShowAnySocket(this as LGraphNode);
      return result;
    };

    const originalConnectionsChange = p.onConnectionsChange;
    p.onConnectionsChange = function (this: ShowAnyNode, ...args: unknown[]) {
      const result = originalConnectionsChange?.apply(this, args);
      const [side, index] = args;
      const input = typeof index === "number" ? this.inputs?.[index] : undefined;
      const ui = this._filShowAnyState?.ui;
      if (side === 1 && input?.name && SHOW_ANY_SOCKET_INPUTS.includes(input.name) && ui) {
        delete ui.text;
        delete ui.data_type;
        delete ui.images;
      }
      updateDynamicShowAnySocket(this);
      return result;
    };

    // Prioritize the universal `source` input for any automatic connection (Search-on-Drag, connectByType, etc.)
    // while keeping the `text` slot accessible for explicit manual drops.
    interface HostSlotConnectProto {
      findInputByType?: (type: unknown) => { index: number; slot: unknown } | undefined;
      findInputSlot?: (type: string, free_slot?: boolean) => number;
      findSlotByType?: (isInput: boolean, type: unknown, ...rest: unknown[]) => number;
      findConnectByTypeSlot?: (isInput: boolean, targetNode: unknown, type: unknown, options: unknown) => number | undefined;
      connectByType?: (slot: number, source_node: LGraphNode, source_slotType: string, opts?: unknown) => unknown;
    }
    const slotConnectProto = p as unknown as HostSlotConnectProto;

    const originalFindInputByType = slotConnectProto.findInputByType;
    slotConnectProto.findInputByType = function (this: LGraphNode, type: unknown) {
      const sourceSlot = this.inputs?.find((i) => i.name === "source");
      const id = inputLinkId(this, sourceSlot);
      if (sourceSlot && (id == null || (graphLink(this.graph, id) as { _dragging?: boolean } | undefined)?._dragging)) {
        const index = this.inputs!.indexOf(sourceSlot);
        return { index, slot: sourceSlot };
      }
      return originalFindInputByType ? originalFindInputByType.call(this, type) : undefined;
    };

    const originalFindInputSlot = slotConnectProto.findInputSlot;
    slotConnectProto.findInputSlot = function (this: LGraphNode, type: string, free_slot?: boolean) {
      const sourceSlotIdx = this.inputs?.findIndex((i) => i.name === "source");
      if (sourceSlotIdx !== undefined && sourceSlotIdx !== -1) {
        const slot = this.inputs![sourceSlotIdx];
        if (!free_slot || !inputConnected(this, slot)) {
          return sourceSlotIdx;
        }
      }
      return originalFindInputSlot ? originalFindInputSlot.apply(this, [type, free_slot]) : -1;
    };

    const originalFindSlotByType = slotConnectProto.findSlotByType;
    slotConnectProto.findSlotByType = function (this: LGraphNode, isInput: boolean, type: unknown, ...rest: unknown[]) {
      if (isInput) {
        const sourceSlotIdx = this.inputs?.findIndex((i) => i.name === "source");
        if (sourceSlotIdx !== undefined && sourceSlotIdx !== -1) {
          const slot = this.inputs![sourceSlotIdx];
          const freeSlot = rest[1] as boolean | undefined;
          if (!freeSlot || !inputConnected(this, slot)) {
            return sourceSlotIdx;
          }
        }
      }
      return originalFindSlotByType ? originalFindSlotByType.apply(this, [isInput, type, ...rest]) : -1;
    };

    const originalFindConnectByTypeSlot = slotConnectProto.findConnectByTypeSlot;
    slotConnectProto.findConnectByTypeSlot = function (
      this: LGraphNode,
      isInput: boolean,
      targetNode: unknown,
      type: unknown,
      options: unknown
    ) {
      if (isInput) {
        const sourceSlotIdx = this.inputs?.findIndex((i) => i.name === "source");
        if (sourceSlotIdx !== undefined && sourceSlotIdx !== -1) {
          const slot = this.inputs![sourceSlotIdx];
          if (!inputConnected(this, slot)) {
            return sourceSlotIdx;
          }
        }
      }
      return originalFindConnectByTypeSlot
        ? originalFindConnectByTypeSlot.apply(this, [isInput, targetNode, type, options])
        : undefined;
    };

    const originalConnectByType = slotConnectProto.connectByType;
    slotConnectProto.connectByType = function (
      this: LGraphNode,
      slot: number,
      source_node: LGraphNode,
      source_slotType: string,
      opts?: unknown
    ) {
      const sourceSlotIdx = this.inputs?.findIndex((i) => i.name === "source");
      if (sourceSlotIdx !== undefined && sourceSlotIdx !== -1 && !inputConnected(this, sourceSlotIdx)) {
        return (this as unknown as { connect: (targetSlot: number, src: LGraphNode, srcSlot: number) => unknown }).connect(
          sourceSlotIdx,
          source_node,
          slot
        );
      }
      return originalConnectByType
        ? originalConnectByType.apply(this, [slot, source_node, source_slotType, opts])
        : null;
    };

    // ComfyUI delivers the standard result to the workflow that owns the prompt.
    const originalExecuted = p.onExecuted;
    p.onExecuted = function (this: ShowAnyNode, message: unknown, ...args: unknown[]) {
      const result = originalExecuted?.apply(this, [message as Record<string, unknown>, ...args]);

      // Suppress ComfyUI core canvas image duplication (ShowAnyPanel renders it in DOM Vue)
      if (this.imgs) delete this.imgs;
      updateShowAnyOutput(this, message);
      return result;
    };

    const originalDrawBackground = p.onDrawBackground;
    p.onDrawBackground = function (this: LGraphNode, ctx: CanvasRenderingContext2D, ...args: unknown[]) {
      const node = this as LGraphNode & { imgs?: unknown[]; imageIndex?: number };
      if (node.imgs) {
        delete node.imgs;
      }
      return originalDrawBackground?.apply(this, [ctx, ...args]);
    };

    const originalDrawForeground = p.onDrawForeground;
    p.onDrawForeground = function (this: LGraphNode, ctx: CanvasRenderingContext2D, ...args: unknown[]) {
      const node = this as LGraphNode & { imgs?: unknown[]; imageIndex?: number };
      if (node.imgs) {
        delete node.imgs;
      }
      return originalDrawForeground?.apply(this, [ctx, ...args]);
    };

    const originalRemoved = p.onRemoved;
    p.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      unmountAllFilWidgets(this);
      return originalRemoved?.apply(this, args);
    };

    installWidgetSocketSync(p, SHOW_ANY_SOCKET_INPUTS, "_filShowAnyState");
    applyFxComposables(nodeType as { prototype?: unknown });
  },
};
