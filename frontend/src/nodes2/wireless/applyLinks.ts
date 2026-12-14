/**
 * Wire a resolution into the graph for real, then put the graph back.
 *
 * This is what runs around prompt building: ComfyUI's serializer only sees
 * actual links, so the channels have to become ones for the length of that
 * call and disappear again immediately. Anything left behind here is a link
 * the user never drew, saved into their workflow.
 *
 * Modern LiteGraph keeps a single source of truth in its link Map. Deleting
 * the temporary entries there also clears the renderer and widget state.
 * Older hosts with independent slot records need those records restored too.
 *
 * `findNode` only looks inside this graph. A cross-graph connection would be
 * registered in the origin's graph, where the target could not resolve it.
 * Each graph gets its own resolution, including subgraphs.
 */

import type { LinkToCreate, NodeId, WirelessGraph, WirelessNode, WirelessSlot } from "./types";
import { allNodes, linkEntries } from "./graphAccess";
import { inputConnected } from "@/nodes2/graphAccess";

export interface AppliedWireless {
  /** How many links were actually made — fewer than requested if a node or slot was missing. */
  created: number;
  temporaryIds: Set<string>;
  /** Put the graph back exactly as it was. Safe to call once; further calls do nothing. */
  restore: () => void;
}

interface InputSnapshot {
  slot: WirelessSlot;
  node: WirelessNode;
  link: number | null | undefined;
}

interface OutputSnapshot {
  slot: WirelessSlot;
  links: number[] | null | undefined;
}

function findNode(graph: WirelessGraph, id: NodeId): WirelessNode | undefined {
  const viaHost = graph.getNodeById?.(id);
  if (viaHost) return viaHost;
  return allNodes(graph).find((n) => String(n.id) === String(id));
}

export function applyWirelessLinks(graph: WirelessGraph, links: LinkToCreate[]): AppliedWireless {
  const inputSnapshots: InputSnapshot[] = [];
  const outputSnapshots: OutputSnapshot[] = [];
  const table = graph.links;
  const modernLinks = table instanceof Map ? table : undefined;
  const legacyLinks = table instanceof Map ? undefined : table;
  const linkIdsBefore = new Set(Array.from(linkEntries(graph), ([id]) => id));
  const addedIds = new Set<NodeId>();
  const temporaryIds = new Set<string>();
  let created = 0;
  let restored = false;

  const restore = () => {
    if (restored) return;
    restored = true;

    if (modernLinks) {
      // LiteGraph's Map.delete invokes the graph's own link removal logic.
      // Leave adjacent reroutes and dynamic inputs alone during serialization.
      for (const id of addedIds) modernLinks.delete(id);
      return;
    }
    if (legacyLinks) {
      for (const id of addedIds) delete legacyLinks[id];
    }

    // Reverse order: if the same slot were ever snapshotted twice, the earliest
    // snapshot — the true original — is the one that lands last.
    for (let i = outputSnapshots.length - 1; i >= 0; i--) {
      const snapshot = outputSnapshots[i];
      if (snapshot.links === undefined) delete snapshot.slot.links;
      else snapshot.slot.links = snapshot.links;
    }
    for (let i = inputSnapshots.length - 1; i >= 0; i--) {
      const snapshot = inputSnapshots[i];
      if (snapshot.link === undefined) delete snapshot.slot.link;
      else snapshot.slot.link = snapshot.link;
      const current = snapshot.node.inputs?.find((slot) => slot.name === snapshot.slot.name);
      if (current && current !== snapshot.slot) {
        if (snapshot.link === undefined) delete current.link;
        else current.link = snapshot.link;
      }
    }
  };

  // Earlier connections may grow or compact a receiver's slots.
  const requests = links.map((link) => ({ link, inputName: findNode(graph, link.target_id)?.inputs?.[link.target_slot]?.name }));
  function collectTemporaryIds(): void {
    for (const [id] of linkEntries(graph)) {
      if (linkIdsBefore.has(id)) continue;
      addedIds.add(id);
      temporaryIds.add(String(id));
    }
  }
  try {
    for (const { link, inputName } of requests) {
      const origin = findNode(graph, link.origin_id);
      const target = findNode(graph, link.target_id);
      if (!origin || !target || !origin.connect) continue;
      const outputSlot = origin.outputs?.[link.origin_slot];
      const targetSlot = target.inputs?.findIndex((slot) => slot.name === inputName) ?? -1;
      const inputSlot = target.inputs?.[targetSlot];
      if (!outputSlot || !inputSlot || inputConnected(target, targetSlot)) continue;

      if (!modernLinks) {
        inputSnapshots.push({ slot: inputSlot, node: target, link: inputSlot.link });
        outputSnapshots.push({ slot: outputSlot, links: outputSlot.links ? [...outputSlot.links] : outputSlot.links });
      }
      origin.connect(link.origin_slot, target, targetSlot);
      if (inputConnected(target, inputSlot.name)) created += 1;
    }
    collectTemporaryIds();
  } catch (error) {
    collectTemporaryIds();
    restore();
    throw error;
  }
  return { created, restore, temporaryIds };
}
