import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow, expectInputTextToFit } from "./comfyWindow";

test.describe("Krea2 Tiled Diffusion on a real ComfyUI canvas", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  test("keeps edited diffusion settings through workflow save and reload", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);

    await page.evaluate(async () => {
      const node = window.LiteGraph.createNode("FiLKrea2TiledDiffusion") as { pos: [number, number] } | null;
      if (!node) throw new Error("FiLKrea2TiledDiffusion did not instantiate");
      node.pos = [80, 80];
      window.app.graph.add(node);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(node);
      window.app.canvas?.setDirty?.(true, true);
    });

    const panel = page.locator(".fil-krea2-root");
    await expect(panel).toBeVisible();
    await panel.locator("textarea").fill("Preserve the face and clothing; restore fine fabric texture.");

    const field = (label: RegExp) => panel.locator(".fil-krea2-field").filter({ hasText: label });
    await field(/Upscale factor/i).locator('input[type="text"]').fill("3.5");
    await field(/Upscale factor/i).locator('input[type="text"]').press("Enter");
    await field(/Denoise/i).locator('input[type="text"]').fill("0.45");
    await field(/Denoise/i).locator('input[type="text"]').press("Enter");
    const seed = field(/Seed/i).locator('input[type="text"]');
    await seed.fill(String(Number.MAX_SAFE_INTEGER));
    await seed.press("Enter");
    await expect(seed).toHaveValue(String(Number.MAX_SAFE_INTEGER));
    await expectInputTextToFit(seed);
    await field(/Overlap/i).locator("select").selectOption("384px (ultra-smooth)");
    await field(/Color match/i).locator("select").selectOption("wavelet");

    const stateBefore = await page.evaluate(() => {
      const node = (window.app.graph._nodes as Array<{
        comfyClass?: string;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLKrea2TiledDiffusion");
      const state = node?._filVueApps?.fil_krea2_view?.state.nodeState;
      if (!state) throw new Error("Krea2 Tiled Diffusion panel did not mount");
      return JSON.parse(JSON.stringify(state)) as Record<string, unknown>;
    });

    const saved = await page.evaluate(() => JSON.parse(JSON.stringify(window.app.graph.serialize?.())));
    await page.evaluate(async (data) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(data);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    }, saved);

    const stateAfter = await page.evaluate(() => {
      const node = (window.app.graph._nodes as Array<{
        comfyClass?: string;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLKrea2TiledDiffusion");
      const state = node?._filVueApps?.fil_krea2_view?.state.nodeState;
      if (!state) throw new Error("Krea2 Tiled Diffusion state did not remount");
      return JSON.parse(JSON.stringify(state)) as Record<string, unknown>;
    });
    const queuedInputs = await page.evaluate(async () => {
      const app = window.app as unknown as {
        graph: { _nodes: Array<{ id: number; comfyClass?: string }> };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs?: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => item.comfyClass === "FiLKrea2TiledDiffusion");
      if (!node) throw new Error("Krea2 Tiled Diffusion is missing after workflow reload");
      return (await app.graphToPrompt()).output[String(node.id)]?.inputs;
    });

    expect(stateBefore).toMatchObject({
      upscale_factor: 3.5,
      denoise: 0.45,
      seed: Number.MAX_SAFE_INTEGER,
      tile_overlap: "384px (ultra-smooth)",
      color_match: "wavelet",
      prompt: "Preserve the face and clothing; restore fine fabric texture.",
    });
    expect(stateAfter).toMatchObject(stateBefore);
    expect(queuedInputs).toMatchObject({
      upscale_factor: 3.5,
      denoise: 0.45,
      seed: Number.MAX_SAFE_INTEGER,
      tile_overlap: "384px (ultra-smooth)",
      color_match: "wavelet",
      prompt: "Preserve the face and clothing; restore fine fabric texture.",
    });
  });
});
