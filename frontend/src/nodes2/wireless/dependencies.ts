import { linkEntries } from "./graphAccess";
import type { LinkToCreate, NodeId, WirelessGraph } from "./types";

/** Whether a proposed origin → target edge closes a dependency path. */
export function dependencyCycles(graph: WirelessGraph, wireless: LinkToCreate[] = []) {
  const downstream = new Map<string, Set<string>>();
  function add(origin: NodeId, target: NodeId): void {
    const key = String(origin);
    const next = downstream.get(key) ?? new Set<string>();
    next.add(String(target));
    downstream.set(key, next);
  }
  for (const [, link] of linkEntries(graph)) {
    if (link) add(link.origin_id, link.target_id);
  }
  for (const link of wireless) add(link.origin_id, link.target_id);

  function wouldCycle(origin: NodeId, target: NodeId): boolean {
    const goal = String(origin);
    const pending = [String(target)];
    const seen = new Set<string>();
    while (pending.length) {
      const current = pending.pop()!;
      if (current === goal) return true;
      if (seen.has(current)) continue;
      seen.add(current);
      for (const next of downstream.get(current) ?? []) pending.push(next);
    }
    return false;
  }
  return { add, wouldCycle };
}
