/**
 * Small reads over a `WirelessGraph` that every other module in here needs —
 * kept separate so `channels.ts` and `resolve.ts` stay about their own rules,
 * not about how to poke at a graph-shaped object.
 */

import { graphLink } from "@/nodes2/graphAccess";
import { CHANNEL_NODE_TYPE, type NodeId, type WirelessLink, type WirelessGraph, type WirelessNode } from "./types";

/** The one graph LiteGraph hands us — never recurses into a node's own subgraph, by design (rule 7). */
export function allNodes(graph: WirelessGraph): WirelessNode[] {
  return graph._nodes ?? [];
}

/** Same fallback `recreateNode.ts` uses: `comfyClass` is the stable id, `type` covers hosts that skip it. */
export function nodeTypeName(node: WirelessNode): string | undefined {
  return node.comfyClass ?? node.type;
}

export function isChannelNode(node: WirelessNode): boolean {
  return nodeTypeName(node) === CHANNEL_NODE_TYPE;
}

/** What to show a user for this node — its own header text, falling back to its type, then its id. */
export function nodeTitle(node: WirelessNode): string {
  return node.title?.trim() || nodeTypeName(node) || String(node.id);
}

/** The same lookup, from just an id — for callers building a row list, not walking `node.inputs`. */
export function nodeTitleById(graph: WirelessGraph, id: NodeId): string {
  const node = graph.getNodeById?.(id);
  return node ? nodeTitle(node) : String(id);
}

/**
 * Numeric ids (the normal LiteGraph case) sort numerically; anything else
 * falls back to string order. Either way it is stable and independent of
 * scan order, which is what makes channel numbering (`MODEL`, `MODEL 2`)
 * deterministic across re-runs of the same graph.
 */
export function compareNodeId(a: NodeId, b: NodeId): number {
  const na = typeof a === "number" ? a : Number(a);
  const nb = typeof b === "number" ? b : Number(b);
  if (Number.isFinite(na) && Number.isFinite(nb)) return na - nb;
  return String(a).localeCompare(String(b));
}

/** Enumerate the host's link Map, with a fallback for older graph objects. */
export function linkEntries(graph: WirelessGraph): Iterable<[NodeId, WirelessLink | undefined]> {
  const links = graph.links;
  if (links && typeof links.entries === "function") return links.entries();
  return Object.entries(links ?? {});
}

export interface ResolvedOrigin {
  origin_id: NodeId;
  origin_slot: number;
  type: string;
  /** The slot's own name — what `label` has to differ from to count as renamed. */
  slotName?: string;
  /** The origin slot's label — a rename, or the host echoing the slot's own name. */
  label?: string;
}

/**
 * Follow a link to its source, preferring the source slot's current type.
 */
export function resolveLinkOrigin(graph: WirelessGraph, linkId: NodeId): ResolvedOrigin | null {
  const link = graphLink(graph, linkId);
  if (!link || link.origin_id == null || link.origin_slot == null) return null;
  const originNode = graph.getNodeById?.(link.origin_id);
  const originSlot = originNode?.outputs?.[link.origin_slot];
  const type = originSlot?.type || String(link.type || "*");
  const slotName = originSlot?.name?.trim() || undefined;
  const label = originSlot?.label?.trim() || undefined;
  return { origin_id: link.origin_id, origin_slot: link.origin_slot, type, slotName, label };
}
