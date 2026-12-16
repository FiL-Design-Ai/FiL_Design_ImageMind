import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Cleaner preserves its switches and passthrough link in real ComfyUI workflow data", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const nodeIds = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };

      const seed = make("FiLSeed", [40, 40]);
      const cleaner = make("FiLNeuroCleaner", [380, 40]);
      const anythingSlot = cleaner.inputs.findIndex((input) => input.name === "anything");
      if (anythingSlot < 0) throw new Error("Cleaner has no passthrough input");
      seed.connect(0, cleaner, anythingSlot);
      return { cleanerId: cleaner.id, seedId: seed.id };
    });
    const { cleanerId, seedId } = nodeIds;

    const flushSwitch = page.getByRole("switch", { name: "Flush GPU cache", exact: true });
    const unloadSwitch = page.getByRole("switch", { name: "Unload models", exact: true });
    await expect(flushSwitch).toBeVisible();
    await expect(unloadSwitch).toBeVisible();
    await expect(flushSwitch).toHaveAttribute("aria-checked", "true");
    await expect(unloadSwitch).toHaveAttribute("aria-checked", "true");

    const left = await flushSwitch.boundingBox();
    const right = await unloadSwitch.boundingBox();
    expect(left!.x).toBeCloseTo(right!.x, 0);
    await flushSwitch.click();
    await unloadSwitch.click();
    await expect(flushSwitch).toHaveAttribute("aria-checked", "false");
    await expect(unloadSwitch).toHaveAttribute("aria-checked", "false");

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);
    await expect(flushSwitch).toHaveAttribute("aria-checked", "false");
    await expect(unloadSwitch).toHaveAttribute("aria-checked", "false");

    const restored = await page.evaluate(async ({ id }) => {
      type NodeLike = {
        id: number;
        widgets: Array<{ name: string; value: unknown }>;
        inputs: Array<{ name: string; link: number | null }>;
        _filCleanerState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as NodeLike).id === id) as NodeLike | undefined;
      if (!node) throw new Error("Cleaner did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(id)]?.inputs,
        state: node._filCleanerState?.nodeState,
        widgetValues: node.widgets.slice(0, 2).map((widget) => widget.value),
        anythingLink: node.inputs.find((input) => input.name === "anything")?.link,
      };
    }, { id: cleanerId });

    expect(restored.state).toMatchObject({ clean_vram: false, unload_models: false });
    expect(restored.widgetValues).toEqual([false, false]);
    expect(restored.inputs).toMatchObject({ clean_vram: false, unload_models: false });
    expect(restored.inputs?.anything).toEqual([String(seedId), 0]);
    expect(restored.anythingLink).not.toBeNull();

    await page.evaluate(async (graph) => {
      const legacy = JSON.parse(JSON.stringify(graph));
      const cleaner = legacy.nodes.find((node: { type: string }) => node.type === "FiLNeuroCleaner");
      if (!cleaner) throw new Error("Cleaner missing from serialized workflow");
      cleaner.widgets_values = [false, true, false, false];
      delete cleaner.widgets_values_named;
      await window.app.loadGraphData?.(legacy);
    }, savedGraph);
    await expect(flushSwitch).toHaveAttribute("aria-checked", "false");
    await expect(unloadSwitch).toHaveAttribute("aria-checked", "true");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
