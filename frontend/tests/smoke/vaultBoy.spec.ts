import { expect, test } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";
import { NODE_IDS } from "../../src/api/contracts";

const output = process.env.FIL_THEME_SCREENSHOTS;
test.use({ viewport: { width: 2600, height: 1750 }, ...(output ? { channel: "chrome" } : {}) });

test("Pipboy · distinct Vault Boy scenes on every FiL node", async ({ page }) => {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": true, "Comfy.Templates.HasOpenedLibrary": true,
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
      canvas.setDirty!(true, true);
    });
    const theme = (name: string) => page.evaluate(async value => {
      const app = window.app as unknown as { ui: { settings: { setSettingValue(id: string, value: string): Promise<void> } } };
      await app.ui.settings.setSettingValue("FiL_Design_ImageMind.Theme", value);
    }, name);
    await theme("Pipboy");
    const scenes = new Set<string>();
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
      await expect(page.locator(".fil-vault-screen")).toHaveCount(batch.length);
      for (const type of batch) {
        const frame = page.locator(`.lg-node[data-node-type="${type}"]`);
        const art = frame.locator(".fil-vault-screen > div");
        await expect(art).toBeVisible();
        const scene = await art.evaluate(async el => {
          const style = getComputedStyle(el);
          const sheet = new Image();
          sheet.src = style.backgroundImage.slice(5, -2);
          await sheet.decode();
          return sheet.src + style.backgroundPosition;
        });
        expect(scenes.has(scene), type).toBe(false);
        scenes.add(scene);
        const check = async () => {
          await expect.poll(() => art.evaluate(el => {
            const box = el.getBoundingClientRect();
            const screen = el.parentElement!.getBoundingClientRect();
            const labels = el.closest(".lg-node")!.querySelectorAll('[data-part="slot-label"]');
            return {
              fits: screen.height >= 88 && box.width >= 45 && box.left >= screen.left - 1 &&
                box.right <= screen.right + 1 && box.bottom <= screen.bottom + 1 && box.top >= screen.top - 1,
              overlap: Array.from(labels).filter(label => {
                const b = label.getBoundingClientRect();
                return b.left < box.right && b.right > box.left && b.bottom > box.top && b.top < box.bottom;
              }).map(label => label.textContent),
            };
          }), { message: type, timeout: 4000 }).toEqual({ fits: true, overlap: [] });
        };
        await check();
        if (output) {
          await page.waitForTimeout(type === "FiLProviderLoader" ? 850 : 180);
          const b = (await frame.boundingBox())!;
          await page.screenshot({
            path: output + "/" + type + ".png",
            clip: { x: b.x - 10, y: b.y - 6, width: b.width + 20, height: b.height + 18 },
          });
        }
        if (type === "FiLKSampler") {
          const collapse = frame.locator('[data-part="node-collapse-button"]');
          await collapse.click();
          await expect(art).not.toBeVisible();
          await collapse.click();
          await check();
          await page.evaluate(() => {
            const node = (window.app.graph._nodes as { type: string; size: number[]; setSize(size: number[]): void }[])
              .find(n => n.type === "FiLKSampler")!;
            node.setSize([465, node.size[1]]);
          });
          await expect.poll(async () => (await frame.boundingBox())!.width).toBeGreaterThan(440);
          await check();
        }
      }
      await theme("Default");
      await expect(page.locator(".fil-vault-screen")).toHaveCount(0);
      await theme("Pipboy");
      await expect(page.locator(".fil-vault-screen")).toHaveCount(batch.length);
      await page.evaluate(() => {
        const graph = window.app.graph as typeof window.app.graph & { remove(node: unknown): void };
        for (const node of [...graph._nodes]) graph.remove(node);
      });
      await expect(page.locator(".fil-vault-screen")).toHaveCount(0);
    }
    expect(scenes.size).toBe(NODE_IDS.length);
  } finally { await closeScratchWorkflow(page); }
});
