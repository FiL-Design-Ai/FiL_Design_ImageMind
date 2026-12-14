import type { LGraphLink } from "@/types/comfy";

type Id = number | string;
type Slot = {
  name?: string;
  link?: Id | null;
  links?: Id[] | null;
  toJSON?: () => { link?: Id | null; links?: Id[] | null };
};
type Graph = {
  getLink?: (id: Id) => LGraphLink | null | undefined;
  links?: Map<Id, LGraphLink> | Record<Id, LGraphLink | undefined>;
};
type SlotOwner = { inputs?: readonly unknown[]; outputs?: readonly unknown[] } | null | undefined;
type Node = {
  id?: Id;
  graph?: Graph | null;
  inputs?: Slot[];
  outputs?: Slot[];
  isSubgraphNode?: () => boolean;
  getInputLink?: (index: number) => { id?: Id } | null;
  isInputConnected?: (index: number) => boolean;
  isOutputConnected?: (index: number) => boolean;
};

// Only old hosts and plain workflow records store IDs directly on slots.
// Modern slot accessors are deprecated even for reads, including null checks.
function indexOf(slots: Slot[] | undefined, ref: unknown) {
  if (!slots || ref == null) return -1;
  if (typeof ref === "number") return ref >= 0 && ref < slots.length ? ref : -1;
  if (typeof ref === "string") return slots.findIndex(slot => slot?.name === ref);
  return slots.indexOf(ref as Slot);
}

export function graphLink(graph: unknown, id: unknown): LGraphLink | undefined {
  if (typeof id !== "number" && typeof id !== "string") return;
  const g = graph as Graph | undefined;
  if (g?.getLink) return g.getLink(id) ?? undefined;
  const table = g?.links;
  return table instanceof Map ? table.get(id) : table?.[id];
}

export function inputLinkId(node: SlotOwner, ref: unknown): Id | null {
  const n = node as Node | undefined;
  const i = indexOf(n?.inputs, ref);
  if (!n || i < 0) return null;
  // SubgraphNode overrides getInputLink to resolve an inner output.
  // Read the outer slot snapshot for the physical wire in the parent graph.
  const slot = n.inputs?.[i];
  if (n.isSubgraphNode?.() && slot?.toJSON) return slot.toJSON().link ?? null;
  // LiteGraph throws NullGraphError during onNodeCreated, before graph.add().
  if (n.getInputLink) return n.graph ? n.getInputLink(i)?.id ?? null : null;
  return n.inputs?.[i]?.link ?? null;
}

export function inputConnected(node: SlotOwner, ref: unknown): boolean {
  const n = node as Node | undefined;
  const i = indexOf(n?.inputs, ref);
  if (!n || i < 0) return false;
  return n.isInputConnected ? n.isInputConnected(i) : inputLinkId(n, i) != null;
}

export function outputLinkIds(node: SlotOwner, ref: unknown): Id[] {
  const n = node as Node | undefined;
  const i = indexOf(n?.outputs, ref);
  const slot = n?.outputs?.[i];
  if (!n || !slot) return [];
  // The host serializes fan-out IDs using its link store. getOutputNodes()
  // alone loses parallel wires and target slot numbers.
  if (slot.toJSON) return [...(slot.toJSON().links ?? [])];
  const table = n.graph?.links;
  if (n.isOutputConnected && table instanceof Map) {
    return [...table].filter(([, l]) => l.origin_id === n.id && l.origin_slot === i).map(([id]) => id);
  }
  return [...(slot.links ?? [])];
}

export function outputConnected(node: SlotOwner, ref: unknown): boolean {
  const n = node as Node | undefined;
  const i = indexOf(n?.outputs, ref);
  if (!n || i < 0) return false;
  return n.isOutputConnected ? n.isOutputConnected(i) : outputLinkIds(n, i).length > 0;
}
