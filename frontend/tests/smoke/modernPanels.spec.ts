import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test.use({ viewport: { width: 1440, height: 1360 } });

for (const vue of [false, true]) {
  test(`saved legacy preference is ignored · ${vue ? "Nodes 2.0" : "Classic"}`, async ({page}) => {
    await page.route("**/settings", async route => {
      if (route.request().method() !== "GET") return route.fulfill({ json: {} });
      const response = await route.fetch();
      await route.fulfill({ response, json: {
        ...await response.json(), "Comfy.VueNodes.Enabled": vue,
        "Comfy.Templates.HasOpenedLibrary": true,
        "FiL_Design_ImageMind.Appearance.Modern": false,
      } });
    });
    await page.goto("/");
    await openBlankWorkflow(page);
    try {
      await page.evaluate(() => {
        const node = window.LiteGraph.createNode("FiLOpticScanner") as {pos:number[]};
        node.pos = [120, 80];
        window.app.graph.add(node);
      });
      await expect(page.locator("html")).toHaveAttribute("data-fil-modern", "");
      await expect(page.locator(".fil-review-scanner")).toBeVisible();
    } finally {
      await closeScratchWorkflow(page);
    }
  });

  test(`modern panels keep sampler inputs and palette on reload · ${vue ? "Nodes 2.0" : "Classic"}`, async ({page}) => {
    await page.route("**/settings", async route => {
      if (route.request().method() !== "GET") return route.fulfill({ json: {} });
      const response = await route.fetch();
      const settings = await response.json();
      delete settings["FiL_Design_ImageMind.Appearance.Modern"];
      await route.fulfill({ response, json: {
        ...settings, "Comfy.VueNodes.Enabled": vue,
        // A 496px fixture must not be rounded to 500 by a third-party grid.
        "pysssss.SnapToGrid": false,
        "Comfy.Templates.HasOpenedLibrary": true,
      } });
    });
    await page.goto("/");
    await openBlankWorkflow(page);
    await expect(page.locator("html")).toHaveAttribute("data-fil-modern", "");
    await page.keyboard.press("Escape");
    try {
      await page.evaluate(() => {
        for (const [i, type] of ["FiLTwoStageSamplerV2", "FiLKSampler", "FiLOpticScanner", "FiLOpticScanner", "FiLChannel", "FiLStyleMixer"].entries()) {
          const n = window.LiteGraph.createNode(type) as {pos:number[];size:number[];setSize(s:number[]):void};
          n.pos = [130 + 560 * i, 140];
          window.app.graph.add(n);
          n.setSize([496, n.size[1]]);
        }
      });
      const stage = page.locator("[data-fil-stage-panel]:visible");
      await expect(stage).toHaveCount(1);
      await page.keyboard.press("Escape");
      await stage.locator('[data-mode="manual"]').click();
      const summary = stage.locator(".summary");
      if (await summary.getAttribute("aria-expanded") !== "true") await summary.click();
      const w = stage.locator('[data-field="final_width"]');
      const h = stage.locator('[data-field="final_height"]');
      await w.fill("768");
      await h.fill("512");
      await stage.locator(".swap-size").click();
      await expect(w).toHaveValue("512");
      await expect(h).toHaveValue("768");
      const state = await page.evaluate(async () => {
        const app = window.app as typeof window.app & {
          graphToPrompt():Promise<{workflow:{nodes:Array<{type:string;bgcolor?:string}>};output:Record<string,{class_type:string;inputs:Record<string,unknown>}>}>;
        };
        const before = await app.graphToPrompt();
        await app.loadGraphData!(before.workflow);
        const after = await app.graphToPrompt();
        const inputs = Object.values(after.output).find(x => x.class_type === "FiLTwoStageSamplerV2")!.inputs;
        return [inputs.final_width, inputs.final_height, before.workflow.nodes.filter(n => n.bgcolor === "#121212").length];
      });
      expect(state).toEqual([512, 768, 0]);
      await expect(stage).toHaveCount(1);
      // These two hosts are outside the viewport. The Channel shell must
      // not feed its assigned box back into the next content measurement.
      const readSizes = () => page.evaluate(() => {
        const nodes = window.app.graph._nodes as Array<{type:string;size:number[]}>;
        return [
          nodes.find(n => n.type === "FiLChannel")!.size[1],
          nodes.find(n => n.type === "FiLStyleMixer")!.size[0],
        ];
      });
      await expect.poll(async () => (await readSizes())[1]).toBe(496);
      await page.evaluate(() => new Promise<void>(resolve => {
        let frames = 24;
        const tick = () => { if (--frames) requestAnimationFrame(tick); else resolve(); };
        requestAnimationFrame(tick);
      }));
      expect((await readSizes())[0]).toBeLessThan(260);
    } finally { await closeScratchWorkflow(page); }
  });
}
