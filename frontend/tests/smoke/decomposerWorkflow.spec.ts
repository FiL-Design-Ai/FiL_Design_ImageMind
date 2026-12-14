import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Image Decomposer reacts to an image link and preserves prompt inputs in ComfyUI", async ({ page }) => {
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
        disconnectInput(slot: number): void;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const image = make("EmptyImage", [-360, 40]);
      const decomposer = make("FiLImageDecomposer", [40, 40]);
      const outputSlot = image.outputs.findIndex((output) => output.name === "IMAGE");
      const imageInput = decomposer.inputs.findIndex((input) => input.name === "image");
      if (outputSlot < 0 || imageInput < 0) throw new Error("Missing EmptyImage -> Image Decomposer image socket");
      return { imageId: image.id, decomposerId: decomposer.id, outputSlot, imageInput };
    });

    const panel = page.locator(".fil-idc-root");
    await expect(panel.locator(".fil-idc-hint")).toBeVisible();
    await page.screenshot({ path: "test-results/decomposer-before.png" });
    await page.evaluate(({ decomposerId, imageId, outputSlot, imageInput }) => {
      const decomposer = window.app.graph._nodes.find((item) => (item as { id: number }).id === decomposerId) as {
        inputs: Array<{ name: string; link: number | null }>;
      };
      const image = window.app.graph._nodes.find((item) => (item as { id: number }).id === imageId) as {
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      image.connect(outputSlot, decomposer, imageInput);
    }, ids);
    await expect(panel.locator(".fil-idc-hint")).toHaveCount(0);
    await expect(panel.locator(".fil-w-textarea-box")).toHaveAttribute("title", /add context/);

    await panel.locator("textarea").fill("A red bicycle leaning against a brick wall");
    await panel.getByRole("button", { name: /Russian|Русский/ }).click();

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);
    await expect(panel.locator(".fil-idc-hint")).toHaveCount(0);

    const restored = await page.evaluate(async (decomposerId) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === decomposerId) as Node | undefined;
      if (!node) throw new Error("Image Decomposer did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(decomposerId)]?.inputs,
        imageLink: node.inputs.find((input) => input.name === "image")?.link,
        widgets: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
      };
    }, ids.decomposerId);

    expect(restored.inputs?.prompt).toBe("A red bicycle leaning against a brick wall");
    expect(restored.inputs?.language).toBe("ru");
    expect(restored.imageLink).not.toBeNull();
    expect(restored.widgets).toMatchObject({
      prompt: "A red bicycle leaning against a brick wall",
      language: "ru",
    });

    await panel.locator("textarea").fill("");
    await page.evaluate(({ decomposerId, imageInput }) => {
      const decomposer = window.app.graph._nodes.find((item) => (item as { id: number }).id === decomposerId) as {
        disconnectInput(slot: number): void;
      };
      decomposer.disconnectInput(imageInput);
    }, ids);
    await expect(panel.locator(".fil-idc-hint")).toBeVisible();

    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
