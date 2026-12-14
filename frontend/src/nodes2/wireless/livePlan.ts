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

import { toRaw } from "vue";
import { inputLinkId } from "@/nodes2/graphAccess";
import { isChannelValueInput } from "./types";
import { allNodes, isChannelNode, linkEntries, resolveLinkOrigin } from "./graphAccess";
import { graphsInTree } from "./graphTree";
import { planWireless, type WirelessPlan, type WirelessTreePlan } from "./plan";
import type { WirelessGraph } from "./types";
import { wirelessEnabled } from "@/stores/settings/wirelessSettings";

interface CacheEntry {
  plan: WirelessPlan;
  enabled: boolean;
  fingerprint: unknown[];
}

let cache = new WeakMap<WirelessGraph, CacheEntry>();

/**
 * The resolver needs physical edges for cycle checks, ordered receiver inputs
 * for target indices and source metadata for channel names and types.
 */
function fingerprint(graph: WirelessGraph, previous?: unknown[]): unknown[] {
  // Compare primitive values in place. The common path is an unchanged graph
  // during pan/zoom: no per-input strings, concatenation or JSON encoding.
  // Copy the matched prefix only if something actually changed.
  let next: unknown[] | undefined;
  let index = 0;
  function add(value: unknown): void {
    if (!next && (!previous || index >= previous.length || previous[index] !== value)) {
      next = previous?.slice(0, index) ?? [];
    }
    if (next) next.push(value);
    index++;
  }

  const nodes = allNodes(graph);
  add(nodes.length);
  for (const [id, link] of linkEntries(graph)) {
    if (!link) continue;
    add(id);
    add(link.origin_id);
    add(link.origin_slot);
    add(link.target_id);
    add(link.target_slot);
  }
  add(null);
  for (const node of nodes) {
    add(node.id);
    const channel = isChannelNode(node);
    add(channel);
    // A read-only snapshot does not need to register Vue dependencies.
    // Keep channel inputs reactive for the host's link lookup.
    const inputs = channel ? node.inputs : toRaw(node.inputs);
    add(inputs?.length ?? 0);
    if (!inputs) continue;
    for (let slot = 0; slot < inputs.length; slot++) {
      const input = inputs[slot];
      add(input?.name);
      if (!input) continue;
      if (!channel) {
        add(input.type);
        add(Boolean(input.widget));
        continue;
      }
      if (!isChannelValueInput(input.name)) continue;
      const linkId = inputLinkId(node, slot);
      const origin = linkId == null ? null : resolveLinkOrigin(graph, linkId);
      add(input.label);
      add(linkId);
      add(origin?.origin_id);
      add(origin?.origin_slot);
      add(origin?.type);
      add(origin?.slotName);
      add(origin?.label);
    }
  }
  if (next) return next;
  return previous?.length === index ? previous : previous?.slice(0, index) ?? [];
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
  const current = fingerprint(graph, entry?.fingerprint);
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
