import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Model Cycler disables empty runs and queues exactly the active model count", async ({ page }) => {
  await page.route("**/models_list/**", (route) =>
    route.fulfill({ json: { models: ["first.safetensors", "second.safetensors"] } })
  );
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeGallery = page.getByRole("dialog").getByRole("button", { name: "Close dialog", exact: true });
  await page.addLocatorHandler(closeGallery, async () => { await closeGallery.click(); }, { times: 1 });
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    await page.evaluate(() => {
      const node = window.LiteGraph.createNode("FiLModelCycler") as { id: number; pos: [number, number] } | null;
      if (!node) throw new Error("FiLModelCycler is unavailable");
      node.pos = [40, 40];
      window.app.graph.add(node);
    });

    const panel = page.locator(".fil-cycler-root");
    const run = panel.locator(".fil-cycler-queue-btn");
    await expect(run).toBeDisabled();

    // Populate from a controlled model-list response, then change a real row.
    await panel.locator(".fil-cycler-populate-btn").click();
    await expect(panel.locator(".fil-cycler-row")).toHaveCount(2);
    await expect(run).toBeEnabled();
    await panel.locator(".fil-cycler-row").nth(1).getByRole("switch").click();
    await expect(run).toContainText("(1)");

    const saved = await page.evaluate(() => window.app.graph.serialize?.());
    if (!saved) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), saved);
    await expect(panel.locator(".fil-cycler-row")).toHaveCount(2);
    await expect(panel.locator(".fil-cycler-row").nth(1)).toHaveClass(/disabled/);

    const queued = await page.evaluate(async () => {
      const app = window.app as unknown as {
        queuePrompt: (...args: unknown[]) => Promise<unknown> | unknown;
      };
      const calls: unknown[][] = [];
      app.queuePrompt = (...args) => { calls.push(args.slice(0, 2)); };
      document.querySelector<HTMLElement>(".fil-cycler-queue-btn")?.click();
      await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
      return calls;
    });
    expect(queued).toEqual([[0, 1]]);
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
