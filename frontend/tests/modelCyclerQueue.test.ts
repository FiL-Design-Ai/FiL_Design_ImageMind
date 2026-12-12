/**
 * The Model Cycler must leave the host's Queue button alone.
 *
 * The first draft of `model_cycler.ts` wrapped `app.queuePrompt` on node
 * creation, so that a cycler sitting on the canvas silently raised the batch
 * count to the length of its model list. Pressing Queue for one run produced
 * one run per model, for every workflow and every other pack in the tab, and
 * the wrapper was never removed once installed. Cycling the whole list is a
 * deliberate act — the panel's own `Run All` button — not something the Queue
 * button starts doing behind the user's back.
 *
 * `queuePrompt` is checked by identity rather than by behaviour: a wrapper
 * that happens to forward the same arguments today is still the same global
 * patch on the host, and the next list length is what makes it visible.
 */
import { describe, it, expect, vi } from "vitest";
import { reactive } from "vue";
import { modelCyclerNode } from "@/nodes2/nodes/model_cycler";
import { prepareCyclerPrompt } from "@/nodes2/modelCyclerQueue";
import type { ComfyApp, LGraphNode } from "@/types/comfy";
import { createApp, createNode } from "./fakes/comfyHost";

// A real Vue panel is not what is under test, and the async component would
// pull its whole subtree in — the same shortcut `nodeStateMirror.test.ts` takes.
vi.mock("@/nodes2/domWidgetHost", () => ({
  addFilDomWidget: () => ({ name: "fil_cycler_view", value: {} }),
  unmountAllFilWidgets: () => {},
}));

interface Registrable {
  prototype: {
    onNodeCreated?: (...a: unknown[]) => unknown;
    onExecuted?: (output: Record<string, unknown>, ...a: unknown[]) => unknown;
  };
}

/**
 * Drives the module's real `onNodeCreated` — the hook the old wrapper was
 * installed from. The `_filCyclerState` assertion is the proof that this
 * actually ran: without it a broken registration would leave every
 * `queuePrompt` check passing for the wrong reason.
 */
function registerAndCreate(): { nodeType: Registrable; node: ReturnType<typeof createNode> } {
  const nodeType = { prototype: {} } as Registrable;
  modelCyclerNode.register(nodeType, { name: "FiLModelCycler" } as never);
  const node = createNode({ comfyClass: "FiLModelCycler", id: 1 });
  nodeType.prototype.onNodeCreated?.call(node);
  expect((node as unknown as { _filCyclerState?: unknown })._filCyclerState).toBeTruthy();
  return { nodeType, node };
}

describe("FiLModelCycler and the host queue", () => {
  it("does not replace app.queuePrompt when a node is registered and created", () => {
    const app = createApp();
    (globalThis as { app?: unknown }).app = app;
    const original = app.queuePrompt;

    registerAndCreate();

    expect(app.queuePrompt).toBe(original);

    delete (globalThis as { app?: unknown }).app;
  });

  it("leaves a queuePrompt another extension already wrapped untouched", () => {
    const app = createApp();
    const foreign = vi.fn(async () => ({ output: [] }));
    (app as unknown as { queuePrompt: unknown }).queuePrompt = foreign;
    (globalThis as { app?: unknown }).app = app;

    registerAndCreate();

    expect(app.queuePrompt).toBe(foreign);
    expect(foreign).not.toHaveBeenCalled();

    delete (globalThis as { app?: unknown }).app;
  });
});

/**
 * The panel's only source for which model a run actually used. The `index`
 * widget cannot answer it — the position lives on the server between prompts —
 * so the backend reports it under `ui.fil_cycler` and this is the hand-off.
 */
describe("FiLModelCycler run feedback", () => {
  const run = { position: 2, total: 5, model_name: "sub/flux1-dev.safetensors", clean_name: "flux1-dev" };

  it("hands a finished run to a mounted panel and parks it on the node", () => {
    const { nodeType, node } = registerAndCreate();
    const seen: unknown[] = [];
    const state = (node as unknown as { _filCyclerState: { ui: Record<string, unknown> } })._filCyclerState;
    state.ui.onCycleRun = (r: unknown) => seen.push(r);

    nodeType.prototype.onExecuted?.call(node, { fil_cycler: [run] });

    expect(seen).toEqual([run]);
    // Parked as well as announced: a panel mounting later reads it from here.
    expect((node as unknown as { _filCyclerLastRun?: unknown })._filCyclerLastRun).toEqual(run);
  });

  it("parks the run even with no panel listening", () => {
    const { nodeType, node } = registerAndCreate();

    nodeType.prototype.onExecuted?.call(node, { fil_cycler: [run] });

    expect((node as unknown as { _filCyclerLastRun?: unknown })._filCyclerLastRun).toEqual(run);
  });

  it("ignores an executed message that carries no cycler payload", () => {
    const { nodeType, node } = registerAndCreate();

    nodeType.prototype.onExecuted?.call(node, { images: [{ filename: "x.png" }] });
    nodeType.prototype.onExecuted?.call(node, { fil_cycler: [] });

    expect((node as unknown as { _filCyclerLastRun?: unknown })._filCyclerLastRun).toBeUndefined();
  });
});

it("isolates tab scopes and applies a batch only to the selected node in its subgraph", () => {
  const nested = { _nodes: [] as Array<{ id: number }> };
  const target = { id: 1, graph: nested };
  nested._nodes.push(target);
  const root = { _nodes: [{ id: 1 }, { id: 8, subgraph: nested }] };
  const workflow = { activeWorkflow: { instanceId: "tab-a" } };
  const app = { extensionManager: { workflow } } as unknown as ComfyApp;
  const prompt = () => ({
    workflow: { id: "original", extra: {} as Record<string, unknown> },
    output: {
      "1": { class_type: "FiLModelCycler", inputs: {} },
      "8:1": { class_type: "FiLModelCycler", inputs: {} },
    },
  });
  const first = prompt();
  const batch = { node: reactive(target) as unknown as LGraphNode, index: 0, modelList: "a\nb", sourceMode: "Checkpoints" };
  prepareCyclerPrompt(first, app, root, batch);
  expect(first.output["1"].inputs).toEqual({});
  expect(first.output["8:1"].inputs).toEqual({ batch_index: 0, model_list: "a\nb", source_mode: "Checkpoints" });

  const second = prompt();
  prepareCyclerPrompt(second, app, root, batch);
  expect(second.output["8:1"].inputs).toMatchObject({ batch_index: 1 });
  expect(second.workflow.extra.fil_cycler_scope).toBe(first.workflow.extra.fil_cycler_scope);

  workflow.activeWorkflow = { instanceId: "tab-b" };
  const other = prompt();
  prepareCyclerPrompt(other, app, root);
  expect(other.workflow.extra.fil_cycler_scope).not.toBe(first.workflow.extra.fil_cycler_scope);
  expect(other.output["8:1"].inputs).toEqual({});
});
