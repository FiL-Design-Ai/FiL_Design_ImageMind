import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, nodePanel, openBlankWorkflow } from "./comfyWindow";

test.use({ viewport: { width: 1640, height: 1600 } });

for (const vue of [false, true]) {
test(`FiL panel language updates mounted panels · ${vue ? "Nodes 2.0" : "Classic"}`, async ({ page }) => {
  const settingId = "FiL_Design_ImageMind.Language";
  await page.route("**/api/settings", async (route) => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: {
      ...await response.json(),
      [settingId]: "English",
      "Comfy.VueNodes.Enabled": vue,
      "Comfy.Templates.HasOpenedLibrary": true,
      "FiL_Design_ImageMind.Appearance.Modern": true,
    } });
  });
  await page.route("**/api/settings/**", (route) => route.request().method() === "GET"
    ? route.continue()
    : route.fulfill({ json: {} }));
  // Simulate the locale payload of a server already running before this UI build.
  await page.route("**/fil_design_imagemind/locale/*", (route) => route.fulfill({
    json: route.request().url().endsWith("/ru") ? { ksp_scheduler: "📈 Планировщик", lbl_upscale_factor: "🔍 Множитель апскейла", scn_seed_random: "Случайный", scn_seed_mode_tt: "Случайный режим" } : {},
  }));
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const ids = await page.evaluate(() => {
      const definitions = [
        ["FiLOpticScanner", 100, 160],
        ["FiLSeed", 640, 160],
        ["FiLUpscaleTileCalc", 640, 340],
        ["FiLUpscaleSimple", 640, 880],
        ["FiLKSampler", 1180, 160],
      ] as const;
      return definitions.map(([type, x, y]) => {
        const n = window.LiteGraph.createNode(type) as { id: number; pos: number[]; size: number[]; setSize(size: number[]): void };
        n.pos = [x, y];
        window.app.graph.add(n);
        n.setSize([496, n.size[1]]);
        return n.id;
      });
    });
    const scanner = await nodePanel(page, ids[0], ".fil-scanner-root");
    const seed = await nodePanel(page, ids[1], ".fil-seed-root");
    const calc = await nodePanel(page, ids[2], ".fil-up-root");
    const simple = await nodePanel(page, ids[3], ".fil-up-root");
    const sampler = await nodePanel(page, ids[4], ".fil-ks-root");
    await expect(scanner.locator(".fil-review-launch")).toHaveText("Review prompt ↗");
    await scanner.locator(".fil-review-launch").click();
    const review = page.getByRole("dialog", { name: "Prompt review" });
    await expect(review).toBeVisible();
    await expect(review.getByRole("button", { name: "Fade" })).toBeVisible();
    await expect(review.getByRole("status")).toContainText("Run Optic Scanner with Scene Map enabled");
    await review.getByRole("button", { name: "Close prompt review" }).click();
    await expect(seed.locator(".fil-preview-seed-hint")).toHaveText("On run");
    await expect(calc.locator(".fil-up-hud-lbl")).toHaveText(["Scale", "Tile", "Overlap"]);
    await expect(simple.locator(".fil-up-hud-lbl")).toHaveText(["Scale", "Tile", "Overlap"]);

    await page.evaluate(({ id }) => {
      const app = window.app as typeof window.app & {
        ui: { settings: { setSettingValue(setting: string, value: string): void } };
      };
      app.ui.settings.setSettingValue(id, "Русский");
    }, { id: settingId });

    await expect(scanner.locator(".fil-review-launch")).toHaveText("Проверить промпт ↗");
    await scanner.locator(".fil-review-launch").click();
    const reviewRu = page.getByRole("dialog", { name: "Проверка промпта" });
    await expect(reviewRu).toBeVisible();
    await expect(reviewRu.getByRole("button", { name: "Проявление" })).toBeVisible();
    await expect(reviewRu.getByRole("status")).toContainText("Сначала запусти Scanner");
    await reviewRu.getByRole("button", { name: "Закрыть проверку" }).click();
    await expect(seed.locator(".fil-preview-seed-hint")).toHaveText("При запуске");
    await expect(seed.getByRole("group", { name: "Режим сида" })).toContainText("Случайный");
    for (const upscale of [calc, simple]) {
      await expect(upscale.locator(".fil-up-hud-lbl")).toHaveText(["Масштаб", "Тайл", "Перекрытие"]);
      await expect(upscale.getByRole("button", { name: "🤖 Профиль VRAM" })).toBeVisible();
    }

    const scheduler = sampler.locator(".fil-combo-label").filter({ hasText: "Планировщик" });
    await expect(scheduler).toBeVisible();
    await expect.poll(() => scheduler.evaluate(async (label) => {
      await document.fonts.ready;
      return label.scrollWidth - label.clientWidth;
    })).toBeLessThanOrEqual(1);

    const random = scanner.locator(".fil-review-seed-menu button").first();
    await expect(random).toHaveAttribute("title", "Случайный режим");
    const captions = simple.locator(".fil-ui-preview-caption");
    await expect(captions.filter({ hasText: "Множитель апскейла" })).toHaveCount(1);
    await page.evaluate((id) => {
      const app = window.app as typeof window.app & {
        ui: { settings: { setSettingValue(setting: string, value: string): void } };
      };
      app.ui.settings.setSettingValue(id, "English");
    }, settingId);
    await expect(random).toHaveText("Random");
    await expect(random).toHaveAttribute("title", "Random generates a new seed each run.");
    await expect(captions.filter({ hasText: "Upscale factor" })).toHaveCount(1);
    await expect(simple.locator('.fil-ui-preview-jelly input[aria-label*="Upscale factor"]')).toHaveCount(1);
    await expect(simple.locator('.fil-ui-preview-jelly[title*="Множитель"]')).toHaveCount(0);
    await expect(seed.locator(".fil-preview-seed-hint")).toHaveText("On run");
    await expect(scanner.locator(".fil-review-launch")).toHaveText("Review prompt ↗");
  } finally {
    await closeScratchWorkflow(page);
  }
});
}
