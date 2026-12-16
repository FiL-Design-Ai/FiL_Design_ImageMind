import { expect, test } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";
import { NODE_IDS } from "../../src/api/contracts";

const output = process.env.FIL_THEME_SCREENSHOTS;
test.use({ viewport: { width: 2600, height: 1750 }, ...(output ? { channel: "chrome" } : {}) });

test("Saved Pipboy preference falls back to green Default on every FiL node", async ({ page }) => {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": true, "Comfy.Templates.HasOpenedLibrary": true,
      "FiL_Design_ImageMind.Theme": "Pipboy", "FiL_Design_ImageMind.Appearance.WholeUi": false,
    } });
  });
  await page.route("**/api/settings/*", route => route.request().method() === "GET" ? route.continue() : route.fulfill({ json: {} }));
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await page.keyboard.press("Escape");
    await page.evaluate(() => {
      const canvas = window.app.canvas!;
      const ds = canvas.ds! as unknown as { stopAnimation(): void; changeScale(scale: number): void; offset: number[] };
      ds.stopAnimation();
      ds.changeScale(1);
      ds.offset[0] = ds.offset[1] = 0;
      canvas.setDirty!(true, true);
    });
    await expect(page.locator("html")).toHaveAttribute("data-fil-theme", "default");
    for (let start = 0; start < NODE_IDS.length; start += 4) {
      const batch = NODE_IDS.slice(start, start + 4);
      await page.evaluate(types => {
        for (const [i, type] of types.entries()) {
          const node = window.LiteGraph.createNode(type) as { pos: number[] };
          node.pos = [100 + i * 540, 160];
          window.app.graph.add(node);
        }
        window.app.canvas?.setDirty?.(true, true);
      }, batch);
      for (const type of batch) {
        const frame = page.locator(`.lg-node[data-fil-modern-frame][data-node-type="${type}"]`);
        await expect(frame).toBeVisible();
        await expect.poll(() => frame.evaluate(el => getComputedStyle(el).getPropertyValue("--fil-ui-accent").trim())).toBe("#a4fe1b");
        if (output) await frame.screenshot({path: output + "/" + type + ".png"});
      }
      await expect(page.locator(".fil-vault-screen")).toHaveCount(0);
      await page.evaluate(() => {
        const graph = window.app.graph as typeof window.app.graph & { remove(node: unknown): void };
        for (const node of [...graph._nodes]) graph.remove(node);
      });
      await expect(page.locator(".lg-node[data-fil-modern-frame]")).toHaveCount(0);
    }
  } finally { await closeScratchWorkflow(page); }
});
