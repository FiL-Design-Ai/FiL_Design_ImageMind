<script setup lang="ts">
/**
 * Thin wrapper mounted by `domWidgetHost.ts` around every node's own Vue
 * body (same rationale as the "Change color…" menu item in nodeStyle.ts —
 * one shared mount point instead of every per-node component wiring
 * things individually).
 *
 * `state` arrives by reference and must stay that way: `host/stateBridge.ts`
 * merges a loaded workflow's values into that same reactive object, and
 * replacing it would leave the body watching a detached copy.
 */
import { provide, type Component } from "vue";
import type { LGraphNode } from "@/types/comfy";

const props = defineProps<{ root: Component; state: Record<string, unknown> }>();

export interface FilNodeContext {
  node?: LGraphNode;
  state: Record<string, unknown>;
  resizeNodeHeight: (deltaY: number) => void;
}

function resizeNodeHeight(deltaY: number): void {
  const node = (props.state as Record<string, unknown>)?.node as (LGraphNode & {
    computeSize?: () => [number, number];
    setSize?: (s: [number, number]) => void;
    minSize?: [number, number];
    graph?: { setDirtyCanvas?: (a: boolean, b: boolean) => void };
  }) | undefined;

  if (!node) return;
  const currentSize = node.size ? [node.size[0], node.size[1]] : null;
  if (!currentSize) return;

  const minH = node.minSize ? node.minSize[1] : 60;
  const newH = Math.max(minH, Math.round(currentSize[1] + deltaY));
  if (Math.abs(newH - currentSize[1]) < 0.5) return;

  if (typeof node.setSize === "function") {
    node.setSize([currentSize[0], newH]);
  } else {
    node.size = [currentSize[0], newH];
  }
  node.graph?.setDirtyCanvas?.(true, true);
}

provide("filNodeContext", {
  get node() {
    return (props.state as Record<string, unknown>)?.node as LGraphNode | undefined;
  },
  state: props.state,
  resizeNodeHeight,
});
</script>

<template>
  <div class="fil-node-shell">
    <component :is="root" :state="state" />
  </div>
</template>

<style scoped>
.fil-node-shell {
  position: relative;
  width: 100%;
  box-sizing: border-box;
  /* Pass the host's height through to the node body. `growable` nodes (see
   * domWidgetHost.ts) give the host an explicit pixel height so their panel can
   * hand the spare space to flexible fields; everywhere else the host stays
   * `height: auto`, where a percentage resolves to auto and this is inert. */
  height: 100%;
}
</style>
