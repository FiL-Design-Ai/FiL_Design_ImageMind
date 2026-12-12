import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Style Mixer keeps image sockets, panel state, and optional style inputs after reload", async ({ page }) => {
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
      const mixer = make("FiLStyleMixer", [40, 40]);
      const outputSlot = image.outputs.findIndex((output) => output.name === "IMAGE");
      const image1Input = mixer.inputs.findIndex((input) => input.name === "image_1");
      const image2Input = mixer.inputs.findIndex((input) => input.name === "image_2");
      if (outputSlot < 0 || image1Input < 0 || image2Input < 0) {
        throw new Error("Missing EmptyImage -> Style Mixer image sockets");
      }
      image.connect(outputSlot, mixer, image1Input);
      image.connect(outputSlot, mixer, image2Input);
      return { imageId: image.id, mixerId: mixer.id, outputSlot };
    });

    const panel = page.locator(".fil-style-mixer-root");
    await expect(panel.getByText(/Image 3 Influence/)).toBeVisible();
    await panel.locator("textarea").fill("A glass observatory in a pine forest");

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate(async ({ imageId, mixerId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === mixerId) as Node | undefined;
      if (!node) throw new Error("Style Mixer did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(mixerId)]?.inputs,
        links: node.inputs.filter((input) => input.link != null).map((input) => input.name),
        widgetValues: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        imageNodeStillPresent: app.graph._nodes.some((item) => (item as Node).id === imageId),
      };
    }, ids);

    expect(restored.imageNodeStillPresent).toBe(true);
    expect(restored.links).toEqual(["image_1", "image_2"]);
    expect(restored.inputs?.base_prompt).toBe("A glass observatory in a pine forest");
    expect(restored.inputs?.style_1).toBe("(None)");
    expect(restored.inputs?.weight_1).toBe(1);
    expect(restored.widgetValues).toMatchObject({ base_prompt: "A glass observatory in a pine forest" });
    await expect(panel.getByText(/Image 3 Influence/)).toBeVisible();
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
