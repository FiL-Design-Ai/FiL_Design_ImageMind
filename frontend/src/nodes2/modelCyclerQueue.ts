import { toRaw } from "vue";
import type { ComfyApp, LGraphNode } from "@/types/comfy";

interface CyclerGraph {
  _nodes?: Array<{ id: string | number; subgraph?: CyclerGraph }>;
  rootGraph?: CyclerGraph;
}

interface ActiveWorkflow {
  instanceId?: string;
}

export function activeCyclerWorkflow(app: ComfyApp): ActiveWorkflow | undefined {
  const manager = app.extensionManager as { workflow?: { activeWorkflow?: ActiveWorkflow } } | undefined;
  return manager?.workflow?.activeWorkflow;
}

export function newCyclerToken(): string {
  return globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`;
}

const sessionId = newCyclerToken();
const scopes = new WeakMap<ActiveWorkflow, string>();

export interface CyclerBatch {
  node: LGraphNode;
  index: number;
  modelList: string;
  sourceMode: string;
}

/** The queue bridge reserves the fourth argument for an explicit Model Cycler batch. */
export const CYCLER_BATCH = Symbol("Model Cycler batch");

export function queueCyclerBatch(app: ComfyApp, count: number, batch: Omit<CyclerBatch, "index">): Promise<unknown> | undefined {
  return app.queuePrompt?.(0, count, undefined, { [CYCLER_BATCH]: { ...batch, index: 0 } });
}

interface CyclerPrompt {
  workflow?: { extra?: Record<string, unknown> };
  output?: Record<string, { class_type: string; inputs: Record<string, unknown> }>;
}

export function prepareCyclerPrompt(
  result: unknown, app: ComfyApp, graph?: CyclerGraph | null, batch?: CyclerBatch | null,
): void {
  const prompt = result as CyclerPrompt | undefined;
  const output = prompt?.output;
  if (!output || !Object.values(output).some((entry) => entry?.class_type === "FiLModelCycler")) {
    if (batch) throw new Error("Model Cycler is missing from the queued workflow");
    return;
  }
  const active = activeCyclerWorkflow(app);
  if (active && prompt?.workflow) {
    let scope = active.instanceId ? `${sessionId}:${active.instanceId}` : scopes.get(active);
    if (!scope) {
      scope = newCyclerToken();
      scopes.set(active, scope);
    }
    prompt.workflow.extra = { ...prompt.workflow.extra, fil_cycler_scope: scope };
  }
  if (!batch || !graph) return;

  const destinations: string[] = [];
  const target = toRaw(batch.node);
  const graphOfTarget = toRaw(target.graph);
  function visit(current: CyclerGraph, prefix: string, ancestors: Set<CyclerGraph>): void {
    if (ancestors.has(current)) return;
    if (toRaw(current) === graphOfTarget && current._nodes?.some((node) => toRaw(node) === target)) {
      destinations.push(`${prefix}${target.id}`);
      return;
    }
    const next = new Set(ancestors).add(current);
    for (const node of current._nodes ?? []) {
      if (node.subgraph) visit(node.subgraph, `${prefix}${node.id}:`, next);
    }
  }
  visit(graph.rootGraph ?? graph, "", new Set());
  const entries = destinations.map((id) => output[id]).filter((entry) => entry?.class_type === "FiLModelCycler");
  if (!entries.length) throw new Error("Model Cycler cannot run in the current workflow");
  for (const { inputs } of entries) {
    inputs.batch_index = batch.index;
    inputs.model_list = batch.modelList;
    inputs.source_mode = batch.sourceMode;
  }
  batch.index += 1;
}
