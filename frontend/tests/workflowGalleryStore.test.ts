import { createPinia } from "pinia";
import { afterEach, expect, it, vi } from "vitest";
import { useWorkflowGalleryStore } from "@/stores/workflowGalleryStore";
import { appendWorkflow, type SerializedWorkflow } from "@/stores/workflowAppend";

afterEach(() => vi.unstubAllGlobals());

it("appends a linked template beside the current graph with fresh IDs", async () => {
  const workflow = {
    version: 0.4,
    id: "current-workflow",
    last_node_id: 2,
    last_link_id: 1,
    nodes: [
      { id: 1, pos: [0, 0], size: [100, 100], outputs: [{ links: [1] }] },
      { id: 2, pos: [150, 0], size: [100, 100], inputs: [{ link: 1 }] },
    ],
    links: [[1, 1, 0, 2, 0, "IMAGE"]],
  };
  const loadGraphData = vi.fn();
  vi.stubGlobal("app", { graph: { serialize: () => workflow }, loadGraphData });
  const request = vi.fn().mockResolvedValue({ ok: true, json: async () => workflow });
  vi.stubGlobal("api", { fetchApi: request });

  expect(await useWorkflowGalleryStore(createPinia()).loadTemplate("sample", "append")).toBe(true);
  expect(request).toHaveBeenCalledWith("/fil_design_imagemind/workflows/templates/sample", undefined);
  const merged = loadGraphData.mock.calls[0][0];
  expect(merged.id).toBe("current-workflow");
  expect(merged.nodes.slice(0, 2)).toEqual(workflow.nodes);
  expect(merged.links).toEqual([...workflow.links, [2, 3, 0, 4, 0, "IMAGE"]]);
  expect(merged.nodes[2]).toMatchObject({ id: 3, pos: [370, 0], outputs: [{ links: [2] }] });
  expect(merged.nodes[3]).toMatchObject({ id: 4, inputs: [{ link: 2 }] });
});

it("preserves the active workflow and converts bundled links to its current format", () => {
  const active = {
    version: 1,
    state: { lastNodeId: 10, lastLinkId: 12, lastGroupId: 5, lastRerouteId: 2 },
    nodes: [{ id: 1, pos: [0, 0], size: [80, 50] }],
    extra: { view: "keep" },
  } satisfies SerializedWorkflow & { extra: unknown; state: { lastRerouteId: number } };
  const template: SerializedWorkflow = {
    version: 0.4,
    nodes: [
      { id: 1, pos: [-10, 0], outputs: [{ links: [1] }] },
      { id: 2, pos: [120, 0], inputs: [{ link: 1 }] },
    ],
    links: [[1, 1, 0, 2, 0, "IMAGE"]],
    groups: [{ id: 1, bounding: [-10, 0, 230, 120] }],
  };
  const merged = appendWorkflow(active, template);
  expect(merged).toMatchObject({
    version: 1,
    state: { lastNodeId: 12, lastLinkId: 13, lastGroupId: 6, lastRerouteId: 2 },
    extra: { view: "keep" },
    nodes: [
      active.nodes[0],
      { id: 11, pos: [200, 0], outputs: [{ links: [13] }] },
      { id: 12, inputs: [{ link: 13 }] },
    ],
    links: [{ id: 13, origin_id: 11, origin_slot: 0, target_id: 12, target_slot: 0, type: "IMAGE" }],
    groups: [{ id: 6, bounding: [200, 0, 230, 120] }],
  });
  expect(template.nodes[0]).toMatchObject({ id: 1, pos: [-10, 0], outputs: [{ links: [1] }] });
});
