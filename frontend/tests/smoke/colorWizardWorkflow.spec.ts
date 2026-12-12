import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Color Wizard reports a live reference link and preserves it after workflow reload", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string; link: number | null }>;
        outputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const image = make("EmptyImage", [-360, 40]);
      const color = make("FiLColorWizard", [40, 40]);
      const output = image.outputs.findIndex((item) => item.name === "IMAGE");
      const imageInput = color.inputs.findIndex((item) => item.name === "image");
      const refInput = color.inputs.findIndex((item) => item.name === "reference");
      if (output < 0 || imageInput < 0 || refInput < 0) throw new Error("Missing Color Wizard image inputs");
      image.connect(output, color, imageInput);
      image.connect(output, color, refInput);
      return { colorId: color.id, imageId: image.id };
    });

    const panel = page.locator(".fil-color-wizard-root");
    await expect(panel.getByText("Ref Image")).toBeVisible();

    const graph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!graph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (saved) => window.app.loadGraphData?.(saved), graph);
    await expect(panel.getByText("Ref Image")).toBeVisible();

    const restored = await page.evaluate(({ colorId, imageId }) => {
      type Node = { id: number; inputs: Array<{ name: string; link: number | null }> };
      const nodes = window.app.graph._nodes as Node[];
      const color = nodes.find((node) => node.id === colorId);
      return {
        referenceLink: color?.inputs.find((input) => input.name === "reference")?.link,
        imageLink: color?.inputs.find((input) => input.name === "image")?.link,
        imagePresent: nodes.some((node) => node.id === imageId),
      };
    }, ids);
    expect(restored.imagePresent).toBe(true);
    expect(restored.referenceLink).not.toBeNull();
    expect(restored.imageLink).not.toBeNull();
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
