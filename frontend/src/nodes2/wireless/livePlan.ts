/**
 * The plan the canvas and the diagnostics panel draw from, cached per graph.
 *
 * The overlay runs on every frame, and resolving walks every node and every
 * input — doing that per frame would show up on a large graph. So the result
 * is kept until something that could change it changes.
 *
 * Keyed per graph, not a single slot: a workflow with subgraphs has more than
 * one `WirelessGraph` in play at once — the canvas overlay resolves whichever
 * one is currently open, while the diagnostics panel (`liveTreePlan`) walks
 * all of them in the same tick. A single cached slot would have the two evict
 * each other's result every poll, defeating the cache for both.
 *
 * Two triggers, because neither alone is enough:
 *  - a fingerprint catches topology edits and slot renames before reusing a
 *    resolved plan;
 *  - `invalidateWirelessPlan()` covers what the fingerprint deliberately does
 *    not look at — subscriptions, which live in node properties and are only
 *    ever changed by our own menu.
 */

import { isChannelValueInput } from "./types";
import { allNodes, isChannelNode, resolveLinkOrigin } from "./graphAccess";
import { graphsInTree } from "./graphTree";
import { planWireless, type WirelessPlan, type WirelessTreePlan } from "./plan";
import type { WirelessGraph } from "./types";
import { wirelessEnabled } from "@/stores/settings/wirelessSettings";

interface CacheEntry {
  plan: WirelessPlan;
  enabled: boolean;
  fingerprint: string;
}

let cache = new WeakMap<WirelessGraph, CacheEntry>();

/**
 * The resolver needs physical edges for cycle checks, ordered receiver inputs
 * for target indices and source metadata for channel names and types.
 */
function fingerprint(graph: WirelessGraph): string {
  const nodes = allNodes(graph);
  const parts: string[] = [String(nodes.length)];
  for (const [id, link] of Object.entries(graph.links ?? {})) {
    if (link) parts.push(`${id}:${link.origin_id}:${link.target_id}`);
  }
  for (const node of nodes) {
    if (!isChannelNode(node)) {
      // Dynamic nodes can reorder inputs without changing node/link counts.
      for (const input of node.inputs ?? []) {
        parts.push(`${String(node.id)}/${input.name}/${input.type}/${String(input.link ?? "")}/${Boolean(input.widget)}`);
      }
      continue;
    }
    for (const [slot, input] of (node.inputs ?? []).entries()) {
      if (!input || !isChannelValueInput(input.name)) continue;
      const origin = input.link == null ? null : resolveLinkOrigin(graph, input.link);
      parts.push(JSON.stringify([node.id, slot, input.name, input.label, input.link, origin]));
    }
  }
  return parts.join("|");
}

/** Drop every cached graph. Call after anything the fingerprint cannot see — a subscription edit. */
export function invalidateWirelessPlan(): void {
  cache = new WeakMap();
}

/** The current plan for this one graph, resolved only when something relevant moved. */
export function livePlan(graph: WirelessGraph, backgroundPlan?: WirelessPlan): WirelessPlan {
  const enabled = wirelessEnabled();
  const entry = cache.get(graph);
  // The overlay can reuse the plan from the preceding pass in the same draw.
  if (entry && entry.enabled === enabled && entry.plan === backgroundPlan) return entry.plan;
  const current = fingerprint(graph);
  if (entry && entry.enabled === enabled && entry.fingerprint === current) return entry.plan;

  const plan = planWireless(graph, enabled);
  cache.set(graph, { plan, enabled, fingerprint: current });
  return plan;
}

/**
 * The current plan for every graph in the workflow — the root plus every
 * subgraph definition (`graphTree.ts`) — each resolved through the same
 * per-graph cache `livePlan` uses.
 */
export function liveTreePlan(graph: WirelessGraph): WirelessTreePlan {
  return { entries: graphsInTree(graph).map((g) => ({ graph: g, plan: livePlan(g) })) };
}
