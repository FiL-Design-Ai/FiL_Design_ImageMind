import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Two Stage Sampler V2 snaps to its visible height in Nodes 2.0", async ({ page }) => {
  await page.setViewportSize({ width: 1300, height: 1000 });
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(),
      "Comfy.VueNodes.Enabled": true,
      "Comfy.Templates.HasOpenedLibrary": true,
      "Comfy.SnapToGrid.GridSize": 10,
      "pysssss.SnapToGrid": true,
    } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await page.evaluate(() => {
      const canvas = window.app.canvas as unknown as {
        drawSnapGuide(ctx: CanvasRenderingContext2D, item: { boundingRect: ArrayLike<number> }, ...options: unknown[]): unknown;
        ds: { stopAnimation(): void; changeScale(scale: number): void; offset: number[] };
        setDirty(a: boolean, b: boolean): void;
      };
      const scope = window as Window & { filSnapHeight?: number };
      const native = canvas.drawSnapGuide;
      canvas.drawSnapGuide = function (ctx, item, ...options) {
        scope.filSnapHeight = item.boundingRect[3];
        return native.call(this, ctx, item, ...options);
      };
      const node = window.LiteGraph.createNode("FiLTwoStageSamplerV2") as { pos: number[]; setSize(size: number[]): void };
      node.pos = [320, 130];
      window.app.graph.add(node);
      node.setSize([496, 1200]);
      canvas.ds.stopAnimation();
      canvas.ds.changeScale(0.85);
      canvas.ds.offset[0] = canvas.ds.offset[1] = 0;
      canvas.setDirty(true, true);
    });
    const frame = page.locator('.lg-node[data-node-type="FiLTwoStageSamplerV2"]');
    await expect(frame.locator("[data-fil-stage-panel]")).toBeVisible();
    const header = await frame.locator(".lg-node-header").boundingBox();
    if (!header) throw new Error("Missing sampler header");
    const x = header.x + 100;
    const y = header.y + header.height / 2;
    await page.mouse.move(x, y);
    await page.keyboard.down("Shift");
    await page.mouse.down();
    try {
      await page.mouse.move(x + 65, y + 45, { steps: 8 });
      await expect.poll(() => frame.evaluate(el => {
        const height = (window as Window & { filSnapHeight?: number }).filSnapHeight;
        return typeof height === "number" ? Math.abs(height - (el as HTMLElement).offsetHeight) : Infinity;
      })).toBeLessThanOrEqual(1);
    } finally {
      await page.mouse.up();
      await page.keyboard.up("Shift");
    }
  } finally { await closeScratchWorkflow(page); }
});
