import { inputConnected } from "@/nodes2/graphAccess";
import { wirelessEnabled, wirelessWidgetFeedsEnabled } from "@/stores/settings/wirelessSettings";
import { livePlan } from "./livePlan";
import { graphsInTree } from "./graphTree";
import { allNodes } from "./graphAccess";
import { widgetFeeds } from "./widgetFeeds";
import type { WirelessGraph, WirelessNode } from "./types";

/** Only resolved deliveries own a field: a missing or ambiguous subscription does not. */
export function wirelessDrivenInputs(graph: WirelessGraph): Map<WirelessNode, Set<string>> {
  const driven = new Map<WirelessNode, Set<string>>();
  if (!wirelessEnabled()) return driven;
  const plan = livePlan(graph);
  const add = (node: WirelessNode | null | undefined, name: string | undefined) => {
    if (!node || !name) return;
    const names = driven.get(node) ?? new Set<string>();
    names.add(name);
    driven.set(node, names);
  };
  for (const link of plan.resolution.links) {
    const node = graph.getNodeById?.(link.target_id);
    add(node, node?.inputs?.[link.target_slot]?.name);
  }
  if (wirelessWidgetFeedsEnabled()) {
    for (const feed of widgetFeeds(graph, plan)) add(graph.getNodeById?.(feed.nodeId), feed.inputName);
  }
  return driven;
}

interface LockableWidget {
  name?: string;
  disabled?: boolean;
  computedDisabled?: boolean;
  element?: HTMLElement;
}

type SyncedNode = WirelessNode & {
  _filWirelessDrivenInputs?: Set<string>;
  _filSyncWidgetSockets?: () => void;
};

/**
 * After a release, `computedDisabled` is what ComfyUI would compute from the
 * physical link alone. ComfyUI refreshes it only on link changes, so a stale
 * value would keep a seed and its control disabled after the feed is gone.
 * A seed's control reads the seed's `computedDisabled`, so it follows too.
 */
function releaseComputed(node: WirelessNode, widget: LockableWidget, input: string, linked: boolean): void {
  widget.computedDisabled = linked;
  if (input === "seed" || input === "noise_seed") {
    const control = node.widgets?.find((w) => w.name === "control_after_generate") as LockableWidget | undefined;
    if (control) control.computedDisabled = linked;
  }
}

/** Own disabled flags, never a widget value or a saved graph link. */
export function createWirelessWidgetSync(): (graph: WirelessGraph | null | undefined) => void {
  const locks = new Map<LockableWidget, { disabled: boolean | undefined; node: WirelessNode; input: string }>();
  type Control = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | HTMLButtonElement;
  const controls = new Map<Control, { disabled: boolean; node: WirelessNode; input: string }>();
  const drivenSignatures = new WeakMap<WirelessNode, string>();
  const markedNodes = new Set<SyncedNode>();
  function updateDrivenInputs(node: SyncedNode, names: Set<string>): void {
    node._filWirelessDrivenInputs = names;
    if (names.size) markedNodes.add(node);
    else markedNodes.delete(node);
    // Panel refs can outlive a workflow switch. Notify them only when their
    // wireless inputs change, including when a graph stops being active.
    const signature = [...names].sort().join(",");
    if (drivenSignatures.get(node) === signature) return;
    drivenSignatures.set(node, signature);
    node._filSyncWidgetSockets?.();
  }
  return (graph) => {
    const wanted = new Map<LockableWidget, { node: WirelessNode; input: string }>();
    const inactiveNodes = new Set(markedNodes);
    for (const entry of graph ? graphsInTree(graph) : []) {
      const driven = wirelessDrivenInputs(entry);
      for (const node of allNodes(entry)) {
        const drivenNames = new Set(driven.get(node) ?? []);
        if (drivenNames.has("seed") || drivenNames.has("noise_seed")) {
          drivenNames.add("control_after_generate");
        }
        inactiveNodes.delete(node);
        updateDrivenInputs(node, drivenNames);
        for (const input of driven.get(node) ?? []) {
          const widget = node.widgets?.find((w) => w.name === input) as LockableWidget | undefined;
          if (!widget) continue;
          wanted.set(widget, { node, input });
          // Core's seed cycle belongs to the seed widget too.
          if (input === "seed" || input === "noise_seed") {
            const control = node.widgets?.find((w) => w.name === "control_after_generate") as LockableWidget | undefined;
            if (control) wanted.set(control, { node, input });
          }
        }
      }
    }
    for (const node of inactiveNodes) updateDrivenInputs(node, new Set());
    for (const [widget, saved] of locks) {
      if (wanted.has(widget)) continue;
      const physicallyLinked = Boolean(inputConnected(saved.node, saved.node.inputs?.findIndex((s) => s.name === saved.input) ?? -1));
      widget.disabled = physicallyLinked ? true : saved.disabled;
      if (saved.input === "seed" || saved.input === "noise_seed") releaseComputed(saved.node, widget, saved.input, physicallyLinked);
      locks.delete(widget);
    }
    for (const [widget, target] of wanted) {
      if (!locks.has(widget)) locks.set(widget, { ...target, disabled: widget.disabled });
      widget.disabled = true;
      // ComfyUI's seed-cycle control reads the seed's computedDisabled.
      if (target.input === "seed" || target.input === "noise_seed") widget.computedDisabled = true;
    }
    // DOM widgets (notably native textareas) do not honor the canvas widget flag.
    const wantedControls = new Set<Control>();
    for (const [widget, target] of wanted) {
      const element = widget.element;
      if (!element) continue;
      const selector = "input,textarea,select,button";
      const fields = [...element.querySelectorAll<Control>(selector)];
      if (element.matches(selector)) fields.push(element as Control);
      for (const control of fields) {
        wantedControls.add(control);
        if (!controls.has(control)) controls.set(control, { ...target, disabled: control.disabled });
        control.disabled = true;
      }
    }
    for (const [control, saved] of controls) {
      if (wantedControls.has(control)) continue;
      const physicallyLinked = inputConnected(saved.node, saved.node.inputs?.findIndex((s) => s.name === saved.input) ?? -1);
      control.disabled = physicallyLinked ? true : saved.disabled;
      controls.delete(control);
    }
  };
}
