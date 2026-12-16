import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Cyber Switch adopts the input type and keeps its wire and toggle after reload", async ({ page }) => {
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
        outputs: Array<{ name: string; type: string; label?: string }>;
        widgets: Array<{ name: string; value: unknown }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const image = make("EmptyImage", [-400, 40]);
      const toggle = make("FiLSignalSwitch", [0, 40]);
      const color = make("FiLColorWizard", [400, 40]);
      const imageOut = image.outputs.findIndex((output) => output.name === "IMAGE");
      const input = toggle.inputs.findIndex((item) => item.name === "input");
      const output = toggle.outputs.findIndex((item) => item.name === "output");
      const colorImage = color.inputs.findIndex((item) => item.name === "image");
      if (imageOut < 0 || input < 0 || output < 0 || colorImage < 0) throw new Error("Switch graph sockets are missing");
      image.connect(imageOut, toggle, input);
      toggle.connect(output, color, colorImage);
      return { imageId: image.id, toggleId: toggle.id, colorId: color.id };
    });

    const button = page.locator(".fil-switch-btn");
    await expect(button).toHaveText("ON");
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await button.click();
    await expect(button).toHaveText("OFF");
    await expect(button).toHaveAttribute("aria-pressed", "false");

    const graph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!graph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (saved) => window.app.loadGraphData?.(saved), graph);

    const restored = await page.evaluate(async ({ imageId, toggleId, colorId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        outputs: Array<{ name: string; type: string; label?: string }>;
        widgets: Array<{ name: string; value: unknown }>;
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const nodes = app.graph._nodes as Node[];
      const toggle = nodes.find((node) => node.id === toggleId);
      const color = nodes.find((node) => node.id === colorId);
      const prompt = await app.graphToPrompt();
      return {
        hasImage: nodes.some((node) => node.id === imageId),
        inputLink: toggle?.inputs.find((item) => item.name === "input")?.link,
        outputType: toggle?.outputs[0]?.type,
        outputLabel: toggle?.outputs[0]?.label,
        downstreamLink: color?.inputs.find((item) => item.name === "image")?.link,
        promptEnable: prompt.output[String(toggleId)]?.inputs.enable,
        widgetEnable: toggle?.widgets.find((item) => item.name === "enable")?.value,
      };
    }, ids);

    expect(restored.hasImage).toBe(true);
    expect(restored.inputLink).not.toBeNull();
    expect(restored.downstreamLink).not.toBeNull();
    expect(restored.outputType?.toLowerCase()).toBe("image");
    expect(restored.outputLabel).toBe("image");
    expect(restored.promptEnable).toBe(false);
    expect(restored.widgetEnable).toBe(false);
    await expect(button).toHaveText("OFF");
    await expect(button).toHaveAttribute("aria-pressed", "false");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
