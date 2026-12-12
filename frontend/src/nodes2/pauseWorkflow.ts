/** Remove legacy Pause control links before ComfyUI resolves slot indices. */

type Id = string | number;
type WorkflowLink =
  | [number, Id, number, Id, number, ...unknown[]]
  | { id: number; target_id: Id; target_slot: number };

interface PauseWorkflow {
  nodes?: {
    id: Id;
    type: string;
    inputs?: { name: string }[];
    outputs?: { links?: number[] | null }[];
  }[];
  links?: WorkflowLink[];
  definitions?: { subgraphs?: PauseWorkflow[] };
}

export function isPauseControl(name: string | undefined): boolean {
  return name === "mode" || name === "action";
}

export function migratePauseWorkflow(value: unknown): void {
  if (!value || typeof value !== "object") return;
  const graph = value as PauseWorkflow;
  const nodes = Array.isArray(graph.nodes) ? graph.nodes : [];
  const slotIndices = new Map<string, Map<number, number>>();
  for (const node of nodes) {
    if (node.type !== "FiLPause" || !node.inputs?.some((input) => isPauseControl(input.name))) continue;
    const remap = new Map<number, number>();
    node.inputs = node.inputs.filter((input, index) => {
      if (isPauseControl(input.name)) return false;
      remap.set(index, remap.size);
      return true;
    });
    slotIndices.set(String(node.id), remap);
  }

  if (slotIndices.size && Array.isArray(graph.links)) {
    const dropped = new Set<number>();
    graph.links = graph.links.filter((link) => {
      const tuple = Array.isArray(link);
      const remap = slotIndices.get(String(tuple ? link[3] : link.target_id));
      if (!remap) return true;
      const slot = remap.get(tuple ? link[4] : link.target_slot);
      if (slot === undefined) {
        dropped.add(tuple ? link[0] : link.id);
        return false;
      }
      if (tuple) link[4] = slot;
      else link.target_slot = slot;
      return true;
    });
    if (dropped.size) {
      for (const node of nodes) {
        for (const output of node.outputs ?? []) {
          if (output.links?.some((id) => dropped.has(id))) {
            output.links = output.links.filter((id) => !dropped.has(id));
          }
        }
      }
    }
  }
  for (const subgraph of graph.definitions?.subgraphs ?? []) migratePauseWorkflow(subgraph);
}
