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
