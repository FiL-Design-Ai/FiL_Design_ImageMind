import { describe, it, expect, vi } from "vitest";
import { installShowAnyEarlyResults, rememberShowAnyPrompt, restoreShowAnyOutputs, showAnyNode } from "@/nodes2/nodes/show_any";
import type { ComfyApp, LGraphNode } from "@/types/comfy";

vi.mock("@/nodes2/domWidgetHost", () => ({
  addFilDomWidget: (_node: unknown, _name: unknown, _comp: unknown, opts?: { state?: unknown }) => ({
    name: "fil_show_any_view",
    state: opts?.state ?? { nodeState: {}, ui: {} },
  }),
  unmountAllFilWidgets: () => {},
}));

vi.mock("@/nodes2/widgetInputSockets", () => ({
  exposeWidgetInputSockets: () => {},
  installWidgetSocketSync: () => {},
}));

vi.mock("@/nodes2/applyFxComposables", () => ({
  applyFxComposables: () => {},
}));

function createMockShowAnyNode() {
  const nodeType = {
    prototype: {
      findInputSlot(type: string, free?: boolean) {
        const self = this as { inputs?: Array<{ type: string; link: number | null }> };
        return self.inputs?.findIndex((i) => i.type === type && (!free || i.link == null)) ?? -1;
      },
    },
  } as { prototype: Record<string, unknown> };
  showAnyNode.register(nodeType as never, { name: "FiLShowAny" } as never);

  const mockNode: Partial<LGraphNode> & {
    inputs: Array<{ name: string; type: string; link: number | null }>;
    outputs: Array<{ name: string; type: string; label?: string }>;
    graph: { links: Record<number, unknown>; getNodeById?: ((id: number | string) => unknown) & ReturnType<typeof vi.fn>; setDirtyCanvas?: () => void };
    connect: ReturnType<typeof vi.fn>;
  } = {
    inputs: [
      { name: "source", type: "*", link: null },
      { name: "text", type: "STRING", link: null },
    ],
    outputs: [{ name: "*", type: "*", label: "*" }],
    widgets: [{ name: "text", value: "" }] as never,
    graph: { links: {}, setDirtyCanvas: vi.fn() },
    connect: vi.fn((_slot, _targetNode, _targetSlot) => true),
  };

  Object.setPrototypeOf(mockNode, nodeType.prototype);
  (nodeType.prototype.onNodeCreated as (this: unknown) => unknown).call(mockNode);

  return {
    node: mockNode as unknown as LGraphNode & {
      inputs: Array<{ name: string; type: string; link: number | null; label?: string; color_on?: string; color_off?: string }>;
      outputs: Array<{ name: string; type: string; label?: string; color_on?: string; color_off?: string }>;
      graph: { links: Record<number, unknown>; getNodeById: ReturnType<typeof vi.fn>; setDirtyCanvas: ReturnType<typeof vi.fn> };
    },
    proto: nodeType.prototype,
  };
}

describe("show_any.ts — source slot auto-connection prioritization", () => {
  it("prioritizes source input for findInputByType even when connecting STRING type", () => {
    const { node } = createMockShowAnyNode();
    const result = (node as unknown as { findInputByType: (type: string) => { index: number; slot: { name: string } } }).findInputByType("STRING");

    expect(result).toBeDefined();
    expect(result?.index).toBe(0);
    expect(result?.slot.name).toBe("source");
  });

  it.each(["STRING", "IMAGE", "LATENT", "INT", "*"])("routes %s only to source", (type) => {
    const { node, proto } = createMockShowAnyNode();
    const findSlot = proto.findSlotByType as (...args: unknown[]) => unknown;
    const connect = proto.onConnectInput as (...args: unknown[]) => boolean;
    expect(findSlot.call(node, true, type)).toBe(0);
    expect(connect.call(node, 0, type)).toBe(true);
    expect(connect.call(node, 1, type)).toBe(false);
  });

  it("does not offer text when the universal input is occupied", () => {
    const { node, proto } = createMockShowAnyNode();
    node.inputs[0].link = 1;
    const findByType = proto.findInputByType as (...args: unknown[]) => unknown;
    const findSlot = proto.findSlotByType as (...args: unknown[]) => unknown;
    expect(findByType.call(node, "STRING")).toBeUndefined();
    expect(findSlot.call(node, true, "STRING", false, true, true)).toBe(-1);
  });

  it("rejects a second connection while a legacy text link is connected", () => {
    const { node, proto } = createMockShowAnyNode();
    node.inputs[1].link = 1;
    const findByType = proto.findInputByType as (...args: unknown[]) => unknown;
    const connect = proto.onConnectInput as (...args: unknown[]) => boolean;
    expect(findByType.call(node, "IMAGE")).toBeUndefined();
    expect(connect.call(node, 0, "IMAGE")).toBe(false);
    expect(node.inputs[1].link).toBe(1);
  });
});

describe("show_any.ts — dynamic type resolution & slot renaming", () => {
  it("dynamically resolves direct IMAGE connection, renames input label and output type/name/label, and sets colors", () => {
    const { node, proto } = createMockShowAnyNode();
    const sourceNode = {
      id: 10,
      outputs: [{ name: "image", type: "IMAGE" }],
    };
    node.graph.getNodeById = vi.fn((id: string | number) => (Number(id) === 10 ? (sourceNode as never) : null));
    node.graph.links = {
      1: { id: 1, origin_id: 10, origin_slot: 0, type: "IMAGE" },
    };

    // Connect source to link 1
    node.inputs![0].link = 1;

    // Trigger connection change
    (proto.onConnectionsChange as (this: unknown) => void).call(node);

    // Input slot
    expect(node.inputs![0].name).toBe("source");
    expect(node.inputs![0].label).toBe("IMAGE");
    expect(node.inputs![0].color_on).toBe("#64B5F6");
    expect(node.inputs![0].color_off).toBe("#64B5F6");

    // Output slot
    expect(node.outputs![0].type).toBe("IMAGE");
    expect(node.outputs![0].name).toBe("IMAGE");
    expect(node.outputs![0].label).toBe("IMAGE");
    expect(node.outputs![0].color_on).toBe("#64B5F6");
    expect(node.outputs![0].color_off).toBe("#64B5F6");
  });

  it("recursively resolves upstream type through a Reroute node (* wildcard)", () => {
    const { node, proto } = createMockShowAnyNode();
    const rerouteNode = {
      id: 20,
      inputs: [{ name: "", type: "*", link: 2 }],
      outputs: [{ name: "", type: "*" }],
    };
    const ksamplerNode = {
      id: 30,
      outputs: [{ name: "latent", type: "LATENT" }],
    };

    node.graph.getNodeById = vi.fn((id: string | number) => {
      if (Number(id) === 20) return rerouteNode as never;
      if (Number(id) === 30) return ksamplerNode as never;
      return null;
    });

    node.graph.links = {
      1: { id: 1, origin_id: 20, origin_slot: 0, type: "*" },
      2: { id: 2, origin_id: 30, origin_slot: 0, type: "LATENT" },
    };

    node.inputs![0].link = 1;
    (proto.onConnectionsChange as (this: unknown) => void).call(node);

    expect(node.inputs![0].label).toBe("LATENT");
    expect(node.inputs![0].color_on).toBe("#FF9CF9");
    expect(node.outputs![0].type).toBe("LATENT");
    expect(node.outputs![0].name).toBe("LATENT");
    expect(node.outputs![0].label).toBe("LATENT");
    expect(node.outputs![0].color_on).toBe("#FF9CF9");
  });

  it("resets slots to source and * when wire is disconnected", () => {
    const { node, proto } = createMockShowAnyNode();
    // Initially connected to IMAGE
    node.graph.getNodeById = vi.fn((_id: string | number) => ({ outputs: [{ type: "IMAGE" }] } as never));
    node.graph.links = { 1: { id: 1, origin_id: 1, origin_slot: 0, type: "IMAGE" } };
    node.inputs![0].link = 1;
    (proto.onConnectionsChange as (this: unknown) => void).call(node);

    expect(node.inputs![0].label).toBe("IMAGE");
    expect(node.outputs![0].type).toBe("IMAGE");

    // Disconnect
    node.inputs![0].link = null;
    (proto.onConnectionsChange as (this: unknown) => void).call(node);

    expect(node.inputs![0].name).toBe("source");
    expect(node.inputs![0].label).toBe("source");
    expect(node.inputs![0].color_on).toBeUndefined();
    expect(node.outputs![0].type).toBe("*");
    expect(node.outputs![0].name).toBe("*");
    expect(node.outputs![0].label).toBe("*");
    expect(node.outputs![0].color_on).toBeUndefined();
  });

  it("updates sockets dynamically when onExecuted receives runtime data_type", () => {
    const { node, proto } = createMockShowAnyNode();
    // Unwired or wildcard
    expect(node.outputs![0].type).toBe("*");

    // Execute arrives with MODEL
    (proto.onExecuted as (this: unknown, msg: unknown) => void).call(node, {
      data_type: "MODEL",
      text: "brain model",
    });

    expect(node.inputs![0].label).toBe("MODEL");
    expect(node.inputs![0].color_on).toBe("#B39DDB");
    expect(node.outputs![0].type).toBe("MODEL");
    expect(node.outputs![0].name).toBe("MODEL");
    expect(node.outputs![0].label).toBe("MODEL");
    expect(node.outputs![0].color_on).toBe("#B39DDB");
  });

  it("keeps executed text out of the workflow's manual text widget", () => {
    const { node, proto } = createMockShowAnyNode();
    const state = node._filShowAnyState as { nodeState: Record<string, unknown>; ui: Record<string, unknown> };
    state.nodeState.text = "manual fallback";

    (proto.onExecuted as (this: unknown, msg: unknown) => void).call(node, {
      data_type: ["STRING"],
      text: ["linked result"],
    });

    expect(state.ui.text).toBe("linked result");
    expect(state.nodeState.text).toBe("manual fallback");
    expect(node.widgets?.[0].value).toBe("manual fallback");
  });

  it("restores the host's workflow output without overwriting the manual value", () => {
    const { node } = createMockShowAnyNode();
    const state = node._filShowAnyState as { nodeState: Record<string, unknown>; ui: Record<string, unknown> };
    state.nodeState.text = "manual fallback";
    const owningGraph = { getNodeById: (id: string | number) => id === "1" ? node : null };

    restoreShowAnyOutputs(owningGraph, { "1": { data_type: ["STRING"], text: ["late result"] } });

    expect(state.ui.text).toBe("late result");
    expect(state.nodeState.text).toBe("manual fallback");
  });

  it("applies a result that arrived before acknowledgement only to its submitting node", async () => {
    const { node: source } = createMockShowAnyNode();
    const { node: other } = createMockShowAnyNode();
    source.id = other.id = 1;
    source.graph.getNodeById = vi.fn(() => source);
    other.graph.getNodeById = vi.fn(() => other);
    const prompt = { output: { "1": { class_type: "FiLShowAny" } } };
    rememberShowAnyPrompt(prompt, source.graph);
    const api = Object.assign(new EventTarget(), {
      queuePrompt: (_number: number, _prompt: unknown) => Promise.resolve({ prompt_id: "owned" }),
    });
    installShowAnyEarlyResults({ api, graph: other.graph } as unknown as ComfyApp);
    const queued = api.queuePrompt(0, prompt);
    const executed = (id: string, text: string) => new CustomEvent("executed", {
      detail: { prompt_id: id, node: "1", output: { text: [text], data_type: ["STRING"] } },
    });
    api.dispatchEvent(executed("foreign", "ignore"));
    api.dispatchEvent(executed("owned", "fast result"));
    await queued;

    expect(source._filShowAnyState).toMatchObject({ ui: { text: "fast result" } });
    expect(other._filShowAnyState).toMatchObject({ ui: {} });
    expect((other._filShowAnyState as { ui: Record<string, unknown> }).ui.text).toBeUndefined();
  });

  it.each([
    { kind: "FiLPause", result: { fil_pause: [{ status: "continued" }] } },
    { kind: "FiLSaveImage", result: { fil_results: [{ token: "frame" }] } },
    { kind: "FiLDatasetForge", result: { fil_dataset: [{ status: "checked" }] } },
  ])("delivers an early $kind result only to its own prompt owner", async ({ kind, result }) => {
    const other = { id: 2, onExecuted: vi.fn() };
    const owner = { id: 2, onExecuted: vi.fn(), graph: { getNodeById: () => owner } };
    const prompt = { workflow: {}, output: { "2": { class_type: kind } } };
    rememberShowAnyPrompt(prompt, owner.graph);
    const api = Object.assign(new EventTarget(), {
      queuePrompt: (_number: number, _prompt: unknown) => Promise.resolve({ prompt_id: "owned" }),
    });
    installShowAnyEarlyResults({ api, graph: { getNodeById: () => other } } as unknown as ComfyApp);
    const queued = api.queuePrompt(0, { ...prompt, output: { ...prompt.output } });
    for (const prompt_id of ["foreign", "owned"]) {
      api.dispatchEvent(new CustomEvent("executed", { detail: { prompt_id, node: "2", output: result } }));
    }
    await queued;
    expect(owner.onExecuted).toHaveBeenCalledExactlyOnceWith(result);
    expect(other.onExecuted).not.toHaveBeenCalled();
  });
});

