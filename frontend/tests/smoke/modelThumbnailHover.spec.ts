import { expect, test, type Locator, type Page } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

const covered = "Hover QA/with preview.safetensors";
const uncovered = "Hover QA/without preview.safetensors";
const preview = ".fil-combo-hover-preview img";
const modelFields = {
  pixel_upscaler: ["upscale_models", /Pixel upscaler/],
  hires_ckpt_name: ["checkpoints", /Hires checkpoint/],
  control_net_name: ["controlnet", /ControlNet model/],
} as const;

async function openNode(page: Page, vue: boolean, type: string) {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: {
      ...await response.json(),
      "Comfy.VueNodes.Enabled": vue,
      "Comfy.Templates.HasOpenedLibrary": true,
      "FiL_Design_ImageMind.Language": "English",
      "FiL_Design_ImageMind.Theme": "Default",
    } });
  });
  // On D: the same spec can use adjacent images served by the real backend.
  if (!process.env.FIL_HOVER_REAL_FIXTURES) {
    await page.route("**/models_list/**", route => route.fulfill({ json: { models: [covered, uncovered] } }));
    await page.route("**/model_preview/**", route => {
      const path = new URL(route.request().url()).searchParams.get("path")?.replaceAll("\\", "/");
      if (path !== covered) return route.fulfill({ status: 404 });
      return route.fulfill({
        contentType: "image/png",
        body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0uQAAAAASUVORK5CYII=", "base64"),
      });
    });
    await page.route(/\/object_info(?:\/FiLHighResFix)?(?:\?.*)?$/, async route => {
      const response = await route.fetch();
      const json = await response.json();
      const inputs = json.FiLHighResFix?.input?.required;
      if (inputs) {
        for (const key of Object.keys(modelFields)) {
          const options = inputs[key][1].options as string[];
          inputs[key][1].options = [...options.filter(value => !value.startsWith("Hover QA")), covered, uncovered];
        }
      }
      return route.fulfill({ response, json });
    });
  }
  await page.goto("/");
  await openBlankWorkflow(page);
  await page.waitForFunction(value => Boolean((window.LiteGraph as { vueNodesMode?: boolean }).vueNodesMode) === value, vue);
  await page.evaluate(type => {
    const node = window.LiteGraph.createNode(type) as { pos: number[] } | null;
    if (!node) throw new Error(`Node ${type} is not registered`);
    const canvas = window.app.canvas!;
    const ds = canvas.ds as typeof canvas.ds & { stopAnimation(): void; changeScale(scale: number): void };
    ds.stopAnimation();
    ds.changeScale(1);
    ds.offset![0] = ds.offset![1] = 0;
    node.pos = [245, 110];
    window.app.graph.add(node);
    canvas.setDirty!(true, true);
  }, type);
}

async function expectPreview(page: Page, row: Locator, mode: string) {
  await row.hover();
  const image = page.locator(preview);
  await expect(image).toBeVisible();
  expect(new URL((await image.getAttribute("src"))!, page.url()).pathname).toContain(`/model_preview/${mode}`);
  expect(await image.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
  const rect = (await image.boundingBox())!;
  const viewport = page.viewportSize()!;
  expect(rect.x).toBeGreaterThanOrEqual(0);
  expect(rect.y).toBeGreaterThanOrEqual(0);
  expect(rect.x + rect.width).toBeLessThanOrEqual(viewport.width);
  expect(rect.y + rect.height).toBeLessThanOrEqual(viewport.height);
}

for (const vue of [false, true]) {
  const ui = vue ? "Nodes 2.0" : "Classic";
  for (const [type, source] of [
    ["FiLModelCycler", "diffusion_models"], ["FiLModelCycler", "checkpoints"], ["FiLLoraLoader", "loras"],
  ] as const) {
    test(`${ui}: ${type} Add catalog previews ${source} before selection`, async ({ page }, testInfo) => {
      await openNode(page, vue, type);
      try {
        if (source === "checkpoints") {
          await page.getByRole("button", { name: "Checkpoints", exact: true }).click();
        }
        await page.locator(".fil-band-add").click();
        const catalog = page.locator(".fil-lora-catalog");
        const search = catalog.getByRole("searchbox");
        await search.fill("Hover QA");
        const models = catalog.locator(".fil-lora-catalog-row:not(.fil-lora-folder)");
        const withPreview = models.filter({ hasText: "with preview" });
        const withoutPreview = models.filter({ hasText: "without preview" });
        await expectPreview(page, withPreview, source);
        if (process.env.FIL_HOVER_REAL_FIXTURES) await page.screenshot({ path: testInfo.outputPath("catalog.png") });
        const missing = page.waitForResponse(response => response.url().includes("/model_preview/") && response.url().includes("without%20preview"));
        await withoutPreview.hover();
        expect((await missing).status()).toBe(404);
        await expect(page.locator(preview)).toHaveCount(0);
        await expectPreview(page, withPreview, source);
        await search.fill("no matches");
        await expect(page.locator(preview)).toHaveCount(0);
        await search.fill("Hover QA");
        await expectPreview(page, withPreview, source);
        await withPreview.getByRole("button").click();
        await expect(catalog).toHaveCount(0);
        await expect(page.locator(preview)).toHaveCount(0);
        const row = page.locator(".fil-cycler-row .fil-combo-trigger, .fil-lora-row .fil-combo-trigger").first();
        await expect(row).toContainText("with preview");
      } finally {
        await closeScratchWorkflow(page);
      }
    });
  }

  test(`${ui}: HighRes Fix previews each local model field and keeps its selection`, async ({ page }, testInfo) => {
    // Keep the expanded Advanced section on the canvas in both renderers.
    await page.setViewportSize({ width: 1280, height: 1050 });
    await openNode(page, vue, "FiLHighResFix");
    try {
      const panel = page.locator(".fil-hrf-root");
      await panel.getByRole("button", { name: /advanced/i }).click();
      const controlNetSwitch = panel.locator(".fil-w-segmented").filter({ hasText: /Use ControlNet/ });
      const enableControlNet = controlNetSwitch.getByRole("button", { name: /ON/ });
      await expect(enableControlNet).toBeInViewport();
      await enableControlNet.click();
      for (const [mode, label] of Object.values(modelFields)) {
        const trigger = panel.getByRole("button", { name: label });
        await trigger.click();
        const combo = page.getByRole("listbox").filter({ has: page.getByRole("searchbox") });
        await combo.getByRole("searchbox").fill("Hover QA");
        const option = combo.getByRole("option", { name: /with preview\.safetensors/ });
        await expectPreview(page, option, mode);
        if (mode === "controlnet" && process.env.FIL_HOVER_REAL_FIXTURES) {
          await page.screenshot({ path: testInfo.outputPath("highres.png") });
        }
        await option.click();
        await expect(trigger).toContainText("with preview.safetensors");
        await expect(trigger).toHaveAttribute("aria-expanded", "false");
        // Closing the dropdown can expose another model field under the pointer.
        await page.mouse.move(10, 100);
        await expect(page.locator(preview)).toHaveCount(0);
        await expectPreview(page, trigger, mode);
        await page.mouse.move(10, 100);
        await expect(page.locator(preview)).toHaveCount(0);
      }
    } finally {
      await closeScratchWorkflow(page);
    }
  });
}
