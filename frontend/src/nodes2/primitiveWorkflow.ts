interface WorkflowNode {
  type: string;
  inputs?: { name: string; link?: number | string | null }[];
  outputs?: { links?: (number | string)[] | null }[];
  widgets_values_named?: Record<string, unknown>;
  fil_state?: { nodeState?: Record<string, unknown> };
}

interface Workflow {
  nodes?: WorkflowNode[];
  definitions?: { subgraphs?: Workflow[] };
}

/**
 * A newly connected Primitive can serialize its first widget under the
 * destination's name. ComfyUI recreates it as "value" on load and ignores
 * the positional fallback when a named map exists.
 */
export function restorePrimitiveValues(data: unknown, modules: Record<string, unknown>): void {
  if (!data || typeof data !== "object") return;
  const graph = data as Workflow;
  const nodes = Array.isArray(graph.nodes) ? graph.nodes : [];
  const targets = new Map<string, { node: WorkflowNode; name: string }>();
  for (const node of nodes) {
    if (!Object.hasOwn(modules, node.type)) continue;
    for (const input of node.inputs ?? []) {
      if (input.link != null) targets.set(String(input.link), { node, name: input.name });
    }
  }
  for (const node of nodes) {
    if (node.type !== "PrimitiveNode") continue;
    const named = node.widgets_values_named;
    if (!named) continue;
    const linked = (node.outputs?.[0]?.links ?? []).map(id => targets.get(String(id))).filter(t => t != null);
    if (!Object.hasOwn(named, "value")) {
      const source = linked.find(({ name }) => Object.hasOwn(named, name));
      if (!source) continue;
      named.value = named[source.name];
    }
    // The panel restores its own snapshot after the native widgets are read.
    // Keep connected controls consistent even before the first graphToPrompt.
    for (const { node: target, name } of linked) {
      const widgets = target.widgets_values_named;
      if (!widgets || !Object.hasOwn(widgets, name)) continue;
      widgets[name] = named.value;
      for (const snapshot of [target.fil_state, ...Object.values(widgets)]) {
        const state = (snapshot as WorkflowNode["fil_state"])?.nodeState;
        if (state && Object.hasOwn(state, name)) state[name] = named.value;
      }
    }
  }
  for (const subgraph of graph.definitions?.subgraphs ?? []) restorePrimitiveValues(subgraph, modules);
}
