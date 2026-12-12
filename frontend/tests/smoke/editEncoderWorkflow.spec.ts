import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test.describe("Edit Encoder on a real ComfyUI canvas", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  test("keeps edited panel settings across workflow save and reload", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);

    await page.evaluate(async () => {
      const node = window.LiteGraph.createNode("FiLEditEncoder") as { pos: [number, number] } | null;
      if (!node) throw new Error("FiLEditEncoder did not instantiate");
      node.pos = [80, 80];
      window.app.graph.add(node);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(node);
      window.app.canvas?.setDirty?.(true, true);
    });

    const panel = page.locator(".fil-ee-root");
    await expect(panel).toBeVisible();
    await panel.locator("textarea").first().fill("Keep the subject; replace the background with a rainy street.");
    await panel.getByRole("button", { name: /latents/i }).click();

    const numberInputs = panel.locator('input[type="text"]');
    await expect(numberInputs.first()).toBeVisible();
    await numberInputs.first().fill("1.35");
    await numberInputs.first().press("Enter");
    await numberInputs.nth(2).fill("3.5");
    await numberInputs.nth(2).press("Enter");

    const stateBefore = await page.evaluate(() => {
      const node = (window.app.graph._nodes as Array<{
        comfyClass?: string;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLEditEncoder");
      const state = node?._filVueApps?.fil_edit_encoder_view?.state.nodeState;
      if (!state) throw new Error("Edit Encoder panel state did not mount");
      return JSON.parse(JSON.stringify(state)) as Record<string, unknown>;
    });

    const serialized = await page.evaluate(() =>
      JSON.parse(JSON.stringify(window.app.graph.serialize?.())),
    );
    await page.evaluate(async (data) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(data);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    }, serialized);

    const stateAfter = await page.evaluate(() => {
      const node = (window.app.graph._nodes as Array<{
        comfyClass?: string;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLEditEncoder");
      const state = node?._filVueApps?.fil_edit_encoder_view?.state.nodeState;
      if (!state) throw new Error("Edit Encoder panel state did not remount after workflow load");
      return JSON.parse(JSON.stringify(state)) as Record<string, unknown>;
    });

    expect(stateBefore).toMatchObject({
      prompt: "Keep the subject; replace the background with a rainy street.",
      reference_mode: "latents",
      prompt_strength: 1.35,
      vision_megapixels: 3.5,
    });
    expect(stateAfter).toMatchObject(stateBefore);
    await expect(panel.locator("textarea").first()).toHaveValue(
      "Keep the subject; replace the background with a rainy street.",
    );
    await expect(panel.getByRole("button", { name: /latents/i })).toHaveAttribute("aria-pressed", "true");
  });
});
