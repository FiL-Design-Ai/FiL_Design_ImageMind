import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

const nodeTypes = [
  "FiLHighResFix", "FiLKSampler", "FiLTwoStageSamplerV2", "FiLNoiseControl",
  "FiLPromptDirector", "FiLUltimateUpscale", "FiLDatasetForge",
];

test("seed socket rows expose a dot without a duplicate native control", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "nodes2", "Nodes 2.0 widget rows only");
  await page.setViewportSize({ width: 1600, height: 1280 });
  await page.route("**/settings", async (route) => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": true, "FiL_Design_ImageMind.Language": "English", "FiL_Design_ImageMind.Appearance.Modern": true } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    for (const type of nodeTypes) {
      await test.step(type, async () => {
        await page.evaluate((nodeType) => {
          const graph = window.app.graph as typeof window.app.graph & { remove(node: unknown): void };
          for (const previous of [...graph._nodes]) graph.remove(previous);
          const node = window.LiteGraph.createNode(nodeType) as { pos: [number, number] } | null;
          if (!node) throw new Error(`${nodeType} is unavailable`);
          node.pos = [80, 100];
          graph.add(node);
        }, type);
        const row = page.locator('.lg-node-widget[data-widget-name="seed"]');
        const dot = row.getByTestId("slot-dot");
        const docked = ["FiLHighResFix", "FiLKSampler", "FiLNoiseControl", "FiLUltimateUpscale"].includes(type);
        if (docked) {
          await expect(page.locator(".fil-ui-preview-wire-toggle")).toHaveCount(0);
          await expect(row).toHaveAttribute("data-stage-socket", "seed");
        } else if (type === "FiLPromptDirector") {
          await page.getByRole("button", { name: "Additional settings" }).click();
        } else if (type === "FiLDatasetForge") {
          await page.locator(".fil-ds-root").getByRole("button", { name: "Auto", exact: true }).click();
          await page.getByRole("button", { name: "Caption settings" }).click();
        }
        await expect(dot).toBeVisible();
        {
          const field = type === "FiLNoiseControl"
            ? page.locator('.fil-nsc-seed .fil-w-num-wrap')
            : docked ? page.locator('[data-fil-field="seed"]').first() : page.getByRole("textbox", { name: /seed/i });
          await expect(field).toBeVisible();
          await expect.poll(async () => {
            const [socket, control] = await Promise.all([dot.boundingBox(), field.boundingBox()]);
            if (!socket || !control) return Infinity;
            return Math.abs(socket.y + socket.height / 2 - control.y - control.height / 2);
          }).toBeLessThan(8);
        }
        if (type === "FiLKSampler") {
          const node = page.locator('.lg-node:has(.fil-ks-root)');
          const advanced = node.locator(".fil-ks-root .fil-w-section");
          const sockets = node.locator("[data-stage-socket]:visible");
          await expect(sockets).toHaveCount(6);
          await advanced.click();
          await expect(sockets).toHaveCount(11);
          await expect.poll(() => sockets.evaluateAll(rows => Math.max(...rows.map(row => {
            const key = row.getAttribute("data-stage-socket");
            const field = row.closest(".lg-node")?.querySelector(`[data-fil-field="${key}"]`);
            const dot = row.querySelector('[data-testid="slot-dot"]');
            const middle = (rect: DOMRect) => rect.top + rect.height / 2;
            return field && dot ? Math.abs(middle(field.getBoundingClientRect()) - middle(dot.getBoundingClientRect())) : Infinity;
          })))).toBeLessThan(2);
          await advanced.click();
          await expect(sockets).toHaveCount(6);
        }
        await expect(row.getByRole("spinbutton")).toBeHidden();
        await expect(row.locator("button:visible")).toHaveCount(0);
      });
    }
  } finally {
    await closeScratchWorkflow(page);
  }
});
