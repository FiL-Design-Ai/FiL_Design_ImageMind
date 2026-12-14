import { expect, test, type Page } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

async function openPanelGraph(page: Page, vue: boolean) {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": vue,
      "Comfy.Templates.HasOpenedLibrary": true,
      "FiL_Design_ImageMind.Appearance.Modern": true,
    } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  await page.keyboard.press("Escape");
  await page.evaluate(() => {
    const canvas = window.app.canvas!;
    const ds = canvas.ds! as unknown as { stopAnimation(): void; changeScale(scale: number): void; offset: number[] };
    ds.stopAnimation();
    ds.changeScale(1);
    ds.offset[0] = ds.offset[1] = 0;
    canvas.setDirty!(true, true);
  });
}

test("Classic refuses a real wire on the invisible Seed proxy", async ({ page }) => {
  await openPanelGraph(page, false);
  try {
    await page.evaluate(() => {
      for (const [type, x] of [["PrimitiveInt", 110], ["FiLSeed", 520]] as const) {
        const node = window.LiteGraph.createNode(type) as { pos: number[] };
        node.pos = [x, 200];
        window.app.graph.add(node);
      }
    });
    await expect(page.locator("[data-fil-classic-panel]").first()).toBeVisible();
    const [sx, sy, tx, ty] = await page.evaluate(() => {
      const [source, target] = window.app.graph._nodes as Array<{
        getOutputPos(index: number): number[]; pos: number[];
      }>;
      const rect = window.app.canvas!.canvas!.getBoundingClientRect();
      const [x, y] = source.getOutputPos(0);
      return [rect.x + x, rect.y + y, rect.x + target.pos[0] + 10, rect.y + target.pos[1] + 10];
    });
    await page.mouse.move(sx, sy);
    await page.mouse.down();
    await page.mouse.move(tx, ty, { steps: 14 });
    await page.mouse.up();
    expect(await page.evaluate(() => {
      const node = window.app.graph._nodes[1] as {
        isInputConnected(index: number): boolean; findInputByType(type: string): unknown;
      };
      return [node.isInputConnected(0), !!node.findInputByType("INT")];
    })).toEqual([false, false]);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Nodes 2.0 restores Photo status on each header click and measures the wide Upscaler", async ({ page }) => {
  await openPanelGraph(page, true);
  try {
    await page.evaluate(() => {
      for (const [type, x] of [["FiLPhotoReconstruction", 100], ["FiLUpscaleTileCalc", 625]] as const) {
        const node = window.LiteGraph.createNode(type) as {
          pos: number[]; size: number[]; setSize(size: number[]): void;
        };
        node.pos = [x, 155];
        window.app.graph.add(node);
        node.setSize([496, node.size[1]]);
      }
    });
    const photo = page.locator('.lg-node[data-node-type="FiLPhotoReconstruction"]');
    const status = photo.locator(".fil-ui-photo-status");
    const toggle = photo.locator('[data-part="node-collapse-chevron"]');
    await expect(status).toBeVisible();
    const height = await photo.evaluate(el => el.getBoundingClientRect().height);
    for (let i = 0; i < 3; i++) {
      await toggle.click();
      await expect(status).toBeHidden();
      await toggle.click();
      await expect(status).toBeVisible();
      await expect.poll(() => photo.evaluate(el => el.getBoundingClientRect().height)).toBe(height);
    }
    const up = page.locator('.lg-node[data-node-type="FiLUpscaleTileCalc"]');
    await expect(up.locator(".fil-up-root")).toBeVisible();
    await expect.poll(() => up.evaluate(el => el.getBoundingClientRect().height)).toBeLessThan(500);
  } finally {
    await closeScratchWorkflow(page);
  }
});
