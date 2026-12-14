import { expect, test } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";
import { THEME_VALUE_TO_NAME, panelTheme } from "../../src/styles/panelTheme";

const output = process.env.FIL_THEME_SCREENSHOTS;
test.use({ viewport: { width: 1660, height: 980 }, ...(output ? { channel: "chrome" } : {}) });

for (const vue of [true, false]) test(`FiL panel themes · ${vue ? "Nodes 2.0" : "Classic"}`, async ({ page }) => {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": vue, "Comfy.Templates.HasOpenedLibrary": true,
      "FiL_Design_ImageMind.Theme": "Default", "FiL_Design_ImageMind.Appearance.WholeUi": false,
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
      for (const [i, type] of ["FiLKSampler", "FiLOpticScanner", "FiLSaveImage"].entries()) {
        const node = window.LiteGraph.createNode(type) as { pos: number[] };
        node.pos = [[100, 440, 880][i], 160];
        window.app.graph.add(node);
      }
      canvas.setDirty!(true, true);
    });
    await expect(page.locator(".fil-ks-jelly-shape canvas").first()).toBeVisible();
    await expect(page.locator("[data-fil-rubber]").first()).toBeVisible();
    const palette = () => page.evaluate(() => window.app.graph._nodes.map(n => {
      const { color, bgcolor, boxcolor } = (n as { serialize(): Record<string, string> }).serialize();
      return [color, bgcolor, boxcolor];
    }));
    if (output) await page.addStyleTag({ content: '[data-testid="toast"][data-toast-kind="warning"]{visibility:hidden}' });
    const original = await palette();
    const labels = [...Object.keys(THEME_VALUE_TO_NAME), "Default"];
    for (const label of labels) {
      await page.evaluate(async label => {
        const app = window.app as unknown as { ui: { settings: { setSettingValue(id: string, value: string): Promise<void> } } };
        await app.ui.settings.setSettingValue("FiL_Design_ImageMind.Theme", label);
      }, label);
      const name = THEME_VALUE_TO_NAME[label];
      const { accent, panel } = panelTheme(name);
      const rgb = accent.slice(1).match(/../g)!.map(x => parseInt(x, 16));
      await expect(page.locator("html")).toHaveAttribute("data-fil-theme", name);
      // Nodes 2.0 uses enamel or glass on the active segment. The canvas
      // and Classic still use the flat accent, including after switching back.
      const finishes: Record<string, string> = {
        cyberpunk: "rgb(182, 154, 255)", cyberpunk_2077: "rgb(255, 237, 41)",
        fallout: "rgb(255, 206, 56)", pipboy: "rgb(198, 164, 99)",
      };
      const segment = vue && finishes[name] ? expect.stringContaining(finishes[name])
        : vue && name === "robco" ? "rgb(131, 237, 142)" : `rgb(${rgb.join(", ")})`;
      await expect.poll(() => page.evaluate(() => {
        const track = document.querySelector("[data-fil-rubber]")!;
        const canvas = document.querySelector<HTMLCanvasElement>(".fil-ks-jelly-shape canvas")!;
        const pixel = canvas.getContext("2d")!.getImageData(canvas.width / 2, 108, 1, 1).data;
        const key = getComputedStyle(track, "::after");
        return [key.backgroundImage === "none" ? key.backgroundColor : key.backgroundImage, Array.from(pixel),
          ...window.app.graph._nodes.map(n => (n as { bgcolor: string }).bgcolor)];
      })).toEqual([segment, [...rgb, 255], panel, panel, panel]);
      if (vue && ["fallout", "robco"].includes(name)) {
        const heights = await page.locator(".lg-node[data-fil-modern-frame]").evaluateAll(frames =>
          Object.fromEntries(frames.map(frame => [frame.getAttribute("data-node-type"),
            getComputedStyle(frame, "::after").height])));
        expect(heights).toMatchObject({ FiLKSampler: "201px", FiLOpticScanner: "101px", FiLSaveImage: "61px" });
      }
      if (vue) {
        const screens = page.locator(".fil-vault-screen");
        await expect(screens).toHaveCount(name === "pipboy" ? 3 : 0);
        if (name === "pipboy") {
          await expect.poll(() => screens.evaluateAll(els => els.map(el => el.clientHeight).sort((a, b) => a - b)))
            .toEqual([88, 100, 200]);
        }
      }
      expect(await palette()).toEqual(original);
      if (output) {
        await page.waitForTimeout(300);
        await page.screenshot({ path: `${output}/${vue ? "vue" : "classic"}-${name}.png`, clip: { x: 80, y: 110, width: 1180, height: 665 } });
      }
    }
  } finally { await closeScratchWorkflow(page); }
});
