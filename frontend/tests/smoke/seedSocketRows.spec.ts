import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

const nodeTypes = [
  "FiLHighResFix", "FiLKSampler", "FiLTwoStageSampler", "FiLNoiseControl",
  "FiLPromptDirector", "FiLUltimateUpscale", "FiLDatasetForge",
];

test("seed socket rows expose a dot without a duplicate native control", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "nodes2", "Nodes 2.0 widget rows only");
  await page.route("**/settings", async (route) => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": true } });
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
        await expect(dot).toBeVisible();
        if (type === "FiLPromptDirector" || type === "FiLKSampler") {
          const field = page.locator(type === "FiLPromptDirector" ? ".fil-pd-root" : ".fil-ks-root")
            .getByLabel(/Seed/);
          await expect(field).toBeVisible();
          await expect.poll(async () => {
            const [socket, control] = await Promise.all([dot.boundingBox(), field.boundingBox()]);
            if (!socket || !control) return Infinity;
            return Math.abs(socket.y + socket.height / 2 - control.y - control.height / 2);
          }).toBeLessThan(8);
        } else {
          await expect(row.getByText(/^seed$/i)).toBeVisible();
        }
        await expect(row.getByRole("spinbutton")).toBeHidden();
        await expect(row.locator("button:visible")).toHaveCount(0);
      });
    }
  } finally {
    await closeScratchWorkflow(page);
  }
});
