/**
 * Where wireless channels meet ComfyUI: the graph gains its channel links for
 * the length of one prompt build, and loses them again immediately.
 *
 * This is the pack's only patch of a host method, and it is not a matter of
 * taste. Read from the frontend's own sources:
 *
 *  - `utils/executionUtil.ts` builds the prompt without invoking extensions at
 *    all, so the `graphToPrompt` *extension hook* never fires on queue — the
 *    pack already lost seed randomisation to this (see filExtension.ts).
 *  - `scripts/app.ts` has `ComfyApp.queuePrompt` call
 *    `await this.graphToPrompt(this.rootGraph)`. Through `this`, so an own
 *    property on the app instance shadows the prototype method and is what
 *    runs.
 *
 * Hence two wrappers. `queuePrompt` only sets a depth counter: `graphToPrompt`
 * is also called when saving a workflow and when sharing one, and substituting
 * links there would write invented wires into the user's file.
 */

import type { ComfyApp, LGraphLike, LGraphNode } from "@/types/comfy";
import { LOG_TAG } from "@/constants/brand";
import { useI18n } from "@/composables/useI18n";
import { toast } from "@/stores/toastStore";
import { activeCyclerWorkflow, CYCLER_BATCH, prepareCyclerPrompt, type CyclerBatch } from "@/nodes2/modelCyclerQueue";
import { rememberShowAnyPrompt } from "@/nodes2/nodes/show_any";
import { wirelessEnabled, wirelessWidgetFeedsEnabled } from "@/stores/settings/wirelessSettings";
import { applyWirelessTree, type AppliedWirelessTree, type WirelessPlan, type WirelessTreePlan } from "./plan";
import type { WirelessGraph } from "./types";
import { widgetFeeds } from "./widgetFeeds";

/** The most recent resolution across the whole workflow, for the panel to read. */
let lastTreePlan: WirelessTreePlan | null = null;

export function latestWirelessTreePlan(): WirelessTreePlan | null {
  return lastTreePlan;
}

/**
 * The root graph's own plan, for callers that only care about one graph — the
 * shape the wireless test suite already exercises. `entries[0]` is always the
 * root: `graphsInTree` (`graphTree.ts`) puts it there deliberately.
 */
export function latestWirelessPlan(): WirelessPlan | null {
  return lastTreePlan?.entries[0]?.plan ?? null;
}

interface BridgeState {
  queueDepth: number;
  installed: boolean;
}

const state: BridgeState = { queueDepth: 0, installed: false };

/** True while a queue request is in flight — the one case where links are substituted. */
export function queueingPrompt(): boolean {
  return state.queueDepth > 0;
}

/**
 * Pick the graph being serialized.
 *
 * `queuePrompt` passes `this.rootGraph` explicitly, so the argument is the
 * authority; `app.graph` is only the fallback for callers that pass nothing.
 */
function targetGraph(args: unknown[], app: ComfyApp): WirelessGraph | null {
  const first = args[0] as WirelessGraph | undefined;
  if (first && Array.isArray(first._nodes)) return first;
  const fallback = app.graph as WirelessGraph | undefined;
  return fallback && Array.isArray(fallback._nodes) ? fallback : null;
}

/**
 * Replace same-named widget values with the channel's link, in the prompt
 * only — the graph is never touched (`widgetFeeds.ts` carries the rules).
 * The real host's prompt is `{output: {nodeId: {inputs: {...}}}}`; anything
 * else — a host whose serializer records links only — is left alone.
 */
function injectWidgetFeeds(prompt: unknown, treePlan: WirelessTreePlan): void {
  const output = (prompt as { output?: unknown } | null)?.output;
  if (!output || typeof output !== "object" || Array.isArray(output)) return;
  const byNode = output as Record<string, { inputs?: Record<string, unknown> } | undefined>;
  for (const entry of treePlan.entries) {
    for (const feed of widgetFeeds(entry.graph, entry.plan)) {
      const nodeEntry = byNode[String(feed.nodeId)];
      if (!nodeEntry || typeof nodeEntry !== "object") continue;
      const inputs = nodeEntry.inputs ?? (nodeEntry.inputs = {});
      inputs[feed.inputName] = [feed.origin_id, feed.origin_slot];
    }
  }
}

interface SerializedGraph {
  id?: string;
  links?: Array<[number, ...unknown[]] | { id: number }>;
  nodes?: Array<{
    inputs?: Array<{ link?: number | null }>;
    outputs?: Array<{ links?: number[] | null }>;
  }>;
  definitions?: { subgraphs?: SerializedGraph[] };
}

/** Strip the execution-only wires from the native workflow sent to PNG/history. */
function stripTemporaryLinks(prompt: unknown, root: WirelessGraph, applied: AppliedWirelessTree): void {
  const workflow = (prompt as { workflow?: SerializedGraph } | null)?.workflow;
  if (!workflow) return;
  const definitions = new Map<string, Set<string>>();
  for (const [graph, ids] of applied.temporaryLinks) {
    if (graph !== root && graph.id != null) definitions.set(String(graph.id), ids);
  }
  function clean(graph: SerializedGraph, ids?: Set<string>): void {
    if (ids) {
      if (graph.links) graph.links = graph.links.filter((link) =>
        !ids.has(String(Array.isArray(link) ? link[0] : link.id)));
      for (const node of graph.nodes ?? []) {
        for (const input of node.inputs ?? []) {
          if (input.link != null && ids.has(String(input.link))) input.link = null;
        }
        for (const output of node.outputs ?? []) {
          if (!output.links?.some((id) => ids.has(String(id)))) continue;
          const realLinks = output.links.filter((id) => !ids.has(String(id)));
          output.links = realLinks.length ? realLinks : null;
        }
      }
    }
    for (const child of graph.definitions?.subgraphs ?? []) clean(child, definitions.get(String(child.id)));
  }
  clean(workflow, applied.temporaryLinks.get(root));
}

export function installWirelessPromptBridge(app: ComfyApp): void {
  if (state.installed) return;
  const originalGraphToPrompt = app.graphToPrompt;
  const originalQueuePrompt = app.queuePrompt;
  if (typeof originalGraphToPrompt !== "function") {
    console.warn(`${LOG_TAG} wireless: app.graphToPrompt is missing, channels stay inert`);
    return;
  }

  const nativeJobs = new Set<Promise<unknown>>();
  let batchTail: Promise<unknown> | null = null;
  let cyclerBatch: CyclerBatch | null = null;

  async function queueNative(context: LGraphNode, args: unknown[]) {
    state.queueDepth += 1;
    try {
      return await originalQueuePrompt?.apply(context, args);
    } finally {
      state.queueDepth -= 1;
    }
  }

  app.queuePrompt = async function (this: LGraphNode, ...args: unknown[]) {
    const batch = (args[3] as { [CYCLER_BATCH]?: CyclerBatch } | undefined)?.[CYCLER_BATCH];
    const workflow = activeCyclerWorkflow(app);
    if (batch) {
      // The host serializes an entire batch internally, while its serializer
      // has no request id argument. Reserve that interval for the batch.
      const before = batchTail ?? Promise.allSettled([...nativeJobs]);
      const job = before.catch(() => {}).then(async () => {
        if (workflow !== activeCyclerWorkflow(app)) return false;
        cyclerBatch = batch;
        try {
          return await queueNative(this, args.slice(0, 3));
        } finally {
          cyclerBatch = null;
        }
      });
      batchTail = job;
      try {
        return await job;
      } finally {
        if (batchTail === job) batchTail = null;
      }
    }
    if (batchTail) {
      await batchTail.catch(() => {});
      if (workflow !== activeCyclerWorkflow(app)) return false;
      return await app.queuePrompt!.apply(this, args);
    }
    const job = queueNative(this, args);
    nativeJobs.add(job);
    try {
      return await job;
    } finally {
      nativeJobs.delete(job);
    }
  };

  app.graphToPrompt = async function (this: LGraphNode, ...args: unknown[]) {
    if (!queueingPrompt()) {
      return await originalGraphToPrompt.apply(this, args);
    }

    const graph = targetGraph(args, app);
    if (!graph || !wirelessEnabled()) {
      const prompt = await originalGraphToPrompt.apply(this, args);
      prepareCyclerPrompt(prompt, app, graph, cyclerBatch);
      rememberShowAnyPrompt(prompt, graph as LGraphLike | null);
      return prompt;
    }

    let applied: AppliedWirelessTree | null = null;
    let treePlan: WirelessTreePlan | null = null;
    try {
      const result = applyWirelessTree(graph);
      applied = result;
      treePlan = result.plan;
      lastTreePlan = result.plan;
    } catch (error) {
      // A failure to resolve must not stop the user from running their graph.
      // They lose the channels for this run, not the run. `applied` stays null,
      // so the finally below has nothing to undo.
      console.warn(`${LOG_TAG} wireless: could not apply channels, queueing as drawn:`, error);
    }

    try {
      const prompt = await originalGraphToPrompt.apply(this, args);
      if (applied) stripTemporaryLinks(prompt, graph.rootGraph ?? graph, applied);
      if (treePlan && wirelessWidgetFeedsEnabled()) injectWidgetFeeds(prompt, treePlan);
      prepareCyclerPrompt(prompt, app, graph, cyclerBatch);
      rememberShowAnyPrompt(prompt, graph as LGraphLike);
      if (treePlan?.entries.some(({ plan }) => plan.resolution.selfLoop.length)) {
        const { t } = useI18n();
        toast.warning(t("channel_cycle_skipped", "Channel skipped links that would create a dependency cycle"));
      }
      return prompt;
    } finally {
      // Not conditional on success: a serializer that throws must still leave
      // the graph as the user drew it.
      try {
        applied?.restore();
      } catch (error) {
        console.error(`${LOG_TAG} wireless: failed to remove temporary links:`, error);
      }
    }
  };

  state.installed = true;
}

/** Test seam — the wrappers close over the originals, so a fresh app needs a fresh install. */
export function resetWirelessPromptBridge(): void {
  state.installed = false;
  state.queueDepth = 0;
  lastTreePlan = null;
}
