import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test.describe("LoRA Prompter on a real ComfyUI canvas", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  test("restores trigger wiring and assembled prompt through workflow reload", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);

    const sourceId = await page.evaluate(async () => {
      const source = window.LiteGraph.createNode("FiLPrompter") as { id: number; pos: [number, number] } | null;
      if (!source) throw new Error("FiLPrompter trigger source did not instantiate");
      source.pos = [40, 80];
      window.app.graph.add(source);
      for (let i = 0; i < 50; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      return source.id;
    });
    await page.locator(".fil-pr-root textarea").fill("ohwx, neon");

    const ids = await page.evaluate(async (sourceNodeId) => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string; link?: number | null }>;
        outputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const source = window.app.graph._nodes.find((item) => (item as Node).id === sourceNodeId) as Node | undefined;
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} did not instantiate`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      if (!source) throw new Error("FiLPrompter trigger source disappeared");
      const composer = make("FiLLoraPrompter", [520, 80]);
      const viewer = make("FiLShowAny", [980, 80]);
      const sourceOut = source.outputs.findIndex((slot) => slot.name === "prompt");
      const triggersIn = composer.inputs.findIndex((slot) => slot.name === "triggers");
      const composerOut = composer.outputs.findIndex((slot) => slot.name === "prompt");
      const viewerIn = viewer.inputs.findIndex((slot) => slot.name === "source");
      if ([sourceOut, triggersIn, composerOut, viewerIn].some((slot) => slot < 0)) {
        throw new Error("Expected STRING trigger/prompt sockets are missing");
      }
      source.connect(sourceOut, composer, triggersIn);
      composer.connect(composerOut, viewer, viewerIn);
      for (let i = 0; i < 50; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(composer);
      window.app.canvas?.setDirty?.(true, true);
      return { source: source.id, composer: composer.id, viewer: viewer.id };
    }, sourceId);

    const panel = page.locator(".fil-lp-root");
    await expect(panel).toBeVisible();
    await expect(panel.locator(".fil-lp-chip-text")).toHaveText(["ohwx", "neon"]);
    await panel.locator(".fil-lp-prompt-container textarea").fill("portrait, studio lighting");
    await panel.locator(".fil-lp-chip").filter({ hasText: "ohwx" }).click();
    await panel.locator(".fil-lp-chip").filter({ hasText: "neon" }).click();
    const assembled = "neon, ohwx, portrait, studio lighting";

    const saved = await page.evaluate(() => JSON.parse(JSON.stringify(window.app.graph.serialize?.())));
    await page.evaluate(async (data) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(data);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    }, saved);

    await expect(page.locator(".fil-lp-prompt-container textarea")).toHaveValue(assembled);
    await expect(page.locator(".fil-lp-chip-text")).toHaveText(["ohwx", "neon"]);
    const result = await page.evaluate(async (nodeIds) => {
      const app = window.app as unknown as {
        graph: { links: Record<number, { origin_id?: number; target_id?: number }> | null };
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let output: Record<string, { inputs?: Record<string, unknown> }> | undefined;
      app.api.queuePrompt = (...args) => {
        output = (args[1] as { output: Record<string, { inputs?: Record<string, unknown> }> }).output;
        return { prompt_id: "lora-prompter-workflow-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return {
        inputs: output?.[String(nodeIds.composer)]?.inputs,
        links: Object.values(app.graph.links ?? {}).filter((link) =>
          link.origin_id === nodeIds.source && link.target_id === nodeIds.composer,
        ).length,
      };
    }, ids);

    expect(result.links).toBe(1);
    expect(result.inputs?.prompt).toBe(assembled);
    expect(result.inputs?.triggers).toEqual([String(ids.source), 0]);
  });
});
