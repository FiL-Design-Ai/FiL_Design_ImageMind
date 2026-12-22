import { readFileSync } from "node:fs";
import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test.describe("Show Any on a real ComfyUI canvas", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  test("loads the Show Any link in the shipped Moss workflow", async ({ page }) => {
    const workflow = JSON.parse(readFileSync(
      new URL("../../../example_workflows/fil-moss-image-workflow.json", import.meta.url),
      "utf8",
    ));
    await page.goto("/");
    await openBlankWorkflow(page);

    const saved = await page.evaluate(async (graph) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(graph);
      return window.app.graph.serialize?.();
    }, workflow);
    const showAny = (saved as typeof workflow).nodes.find(
      (node: { type: string }) => node.type === "FiLShowAny",
    );
    expect(showAny.inputs.find((input: { name: string }) => input.name === "source")?.link).toEqual(expect.any(Number));
    expect(showAny.widgets_values).toContain("");
  });

  test("keeps manual fallback text through workflow save and builds the same API input", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);

    const nodeId = await page.evaluate(async () => {
      const node = window.LiteGraph.createNode("FiLShowAny") as { id: number; pos: [number, number] } | null;
      if (!node) throw new Error("FiLShowAny did not instantiate");
      node.pos = [80, 80];
      window.app.graph.add(node);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(node);
      window.app.canvas?.setDirty?.(true, true);
      return node.id;
    });

    const panel = page.locator(".fil-sa-root");
    const text = "Manual fallback from Show Any survives a workflow reload.";
    await expect(panel).toBeVisible();
    await panel.locator("textarea").fill(text);

    const saved = await page.evaluate(() =>
      JSON.parse(JSON.stringify(window.app.graph.serialize?.())),
    );
    await page.evaluate(async (data) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(data);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    }, saved);

    await expect(panel.locator("textarea")).toHaveValue(text);
    const payload = await page.evaluate(async () => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let output: Record<string, Record<string, unknown>> | undefined;
      app.api.queuePrompt = (...args) => {
        output = (args[1] as { output: Record<string, Record<string, unknown>> }).output;
        return { prompt_id: "show-any-workflow-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return output;
    });

    const showAnyInput = payload?.[String(nodeId)] as { inputs?: Record<string, unknown> } | undefined;
    expect(showAnyInput?.inputs?.text).toBe(text);
  });
});

for (const vue of [false, true]) {
  test(`Show Any accepts one wire and preserves legacy text · ${vue ? "Nodes 2.0" : "Classic"}`, async ({ page }) => {
    await page.route("**/settings", async route => {
      if (route.request().method() !== "GET") return route.fulfill({ json: {} });
      const response = await route.fetch();
      await route.fulfill({ response, json: {
        ...await response.json(),
        "Comfy.VueNodes.Enabled": vue,
        "Comfy.Templates.HasOpenedLibrary": true,
        "FiL_Design_ImageMind.Theme": "Default",
      } });
    });
    await page.route("**/api/settings/*", route => route.request().method() === "GET" ? route.continue() : route.fulfill({ json: {} }));
    await page.goto("/");
    await openBlankWorkflow(page);
    try {
      const ids = await page.evaluate(() => {
        type Node = {
          id: number;
          pos: number[];
          inputs: { name: string; link: number | null }[];
          connect(output: number, target: Node, input: number): unknown;
        };
        const make = (type: string, x: number, y: number) => {
          const node = window.LiteGraph.createNode(type) as Node;
          node.pos = [x, y];
          window.app.graph.add(node);
          return node;
        };
        const viewer = make("FiLShowAny", 460, 110);
        const text = make("PrimitiveString", 40, 100);
        const number = make("PrimitiveInt", 40, 255);
        const image = make("EmptyImage", 40, 420);
        window.app.canvas?.centerOnNode?.(viewer);
        for (const producer of [text, number, image]) {
          if (producer.connect(0, viewer, 1)) throw new Error("A second socket accepted a new wire");
          if (!producer.connect(0, viewer, 0)) throw new Error("Universal source refused a wire");
          if (viewer.inputs.filter(input => input.link != null).length !== 1) throw new Error("Multiple connections");
        }
        text.connect(0, viewer, 0);
        return { viewer: String(viewer.id), image: String(image.id) };
      });
      const panel = page.locator(".fil-sa-root");
      await expect(panel).toBeVisible();
      const dot = page.locator(vue ? '[data-node-type="FiLShowAny"] [data-stage-socket="text"]' : '[data-stage-dot="text"]');
      await expect(dot).toHaveCount(1);
      await expect(dot).toBeHidden();
      await expect(panel.locator("textarea")).not.toBeEditable();

      const restored = await page.evaluate(async ids => {
        type Slot = { name: string; link: number | null };
        type Node = {
          id: number;
          inputs: Slot[];
          outputs: { links: number[] }[];
          connect(output: number, target: Node, input: number): unknown;
          disconnectInput(input: number): unknown;
        };
        type SavedLink = [number, number, number, number, number, string]
          | { id: number; origin_id: number; origin_slot: number; target_slot: number };
        const workflow = JSON.parse(JSON.stringify(window.app.graph.serialize?.())) as { nodes: Node[]; links: SavedLink[] };
        const viewer = workflow.nodes.find(node => String(node.id) === ids.viewer)!;
        const linkId = viewer.inputs[0].link;
        const link = workflow.links.find(link => String(Array.isArray(link) ? link[0] : link.id) === String(linkId))!;
        const legacyId = Math.max(...workflow.links.map(link => Number(Array.isArray(link) ? link[0] : link.id))) + 1;
        viewer.inputs[1].link = legacyId;
        const originId = Array.isArray(link) ? link[1] : link.origin_id;
        const originSlot = Array.isArray(link) ? link[2] : link.origin_slot;
        workflow.nodes.find(node => String(node.id) === String(originId))!.outputs[originSlot].links.push(legacyId);
        workflow.links.push(Array.isArray(link)
          ? [legacyId, link[1], link[2], link[3], 1, link[5]]
          : { ...link, id: legacyId, target_slot: 1 });
        await window.app.loadGraphData?.(workflow);
        const nodes = window.app.graph._nodes as Node[];
        const loaded = nodes.find(node => String(node.id) === ids.viewer)!;
        window.app.canvas?.centerOnNode?.(loaded);
        const legacyPair = loaded.inputs.map(input => input.link);
        loaded.disconnectInput(0);
        const extra = nodes.find(node => String(node.id) === ids.image)!.connect(0, loaded, 0);
        return { legacyPair, source: loaded.inputs[0].link, legacy: loaded.inputs[1].link, extra: Boolean(extra) };
      }, ids);
      expect(restored).toEqual({
        legacyPair: [expect.any(Number), expect.any(Number)],
        source: null,
        legacy: expect.any(Number),
        extra: false,
      });
      await expect(dot).toBeVisible();

      await page.evaluate(id => {
        const nodes = window.app.graph._nodes as { id: number; disconnectInput(index: number): void }[];
        nodes.find(node => String(node.id) === id)!.disconnectInput(1);
      }, ids.viewer);
      await expect(dot).toBeHidden();
      await expect(panel.locator("textarea")).toBeEditable();
      await panel.locator("textarea").fill("Manual fallback");
      await expect(panel.locator("textarea")).toHaveValue("Manual fallback");
    } finally {
      await closeScratchWorkflow(page).catch(() => {});
    }
  });
}
