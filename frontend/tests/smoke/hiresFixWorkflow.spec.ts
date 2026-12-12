import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, expectInputTextToFit, expectRestoredWidgetLinks, openBlankWorkflow } from "./comfyWindow";

test("HighRes Fix restores its execution widget connections", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await expectRestoredWidgetLinks(page, "FiLHighResFix", {
      upscale_type: "both", hires_ckpt_name: "(use same)", latent_upscaler: "bilinear",
      pixel_upscaler: "4x-UltraSharp.pth", upscale_by: 1.5, use_same_seed: false,
      seed: 741, hires_steps: 4, denoise: 0.5, iterations: 2, use_controlnet: false,
      control_net_name: "(none)", strength: 0.8, preprocessor: "canny",
    });
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("HighRes Fix sends its zero settings through the KSampler script link", async ({ page }) => {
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
      const hires = make("FiLHighResFix", [-360, 40]);
      const sampler = make("FiLKSampler", [40, 40]);
      const outputSlot = hires.outputs.findIndex((output) => output.name === "script");
      const inputSlot = sampler.inputs.findIndex((input) => input.name === "script");
      if (outputSlot < 0 || inputSlot < 0) throw new Error("Missing HighRes Fix -> KSampler script socket");
      hires.connect(outputSlot, sampler, inputSlot);
      return { hiresId: hires.id, samplerId: sampler.id, outputSlot };
    });

    const panel = page.locator(".fil-hrf-root");
    await panel.getByRole("button", { name: "both" }).click();
    const denoise = panel.getByRole("textbox", { name: "💧 Denoise" });
    await denoise.fill("0");
    await denoise.press("Enter");
    const iterations = panel.locator(".fil-iterations-row input");
    await iterations.fill("0");
    await iterations.press("Enter");
    await expect(denoise).toHaveValue("0");
    await expect(iterations).toHaveValue("0");

    await panel.getByRole("button", { name: /own/i }).click();
    await panel.getByRole("button", { name: "New fixed", exact: true }).click();
    const seed = panel.locator(".fil-w-seedrow-field");
    await seed.fill(String(Number.MAX_SAFE_INTEGER));
    await seed.press("Tab");
    await expectInputTextToFit(seed);
    for (const button of await panel.locator(".fil-w-seedrow-pill").all()) {
      expect(await button.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
    }

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate(async ({ hiresId, samplerId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
        _filHiResFixState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === hiresId) as Node | undefined;
      if (!node) throw new Error("HighRes Fix did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        scriptLink: prompt.output[String(samplerId)]?.inputs.script,
        widgetValues: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        state: node._filHiResFixState?.nodeState,
      };
    }, { hiresId: ids.hiresId, samplerId: ids.samplerId });

    expect(restored.scriptLink).toEqual([String(ids.hiresId), ids.outputSlot]);
    expect(restored.widgetValues).toMatchObject({ upscale_type: "both", denoise: 0, iterations: 0 });
    expect(restored.state).toMatchObject({ upscale_type: "both", denoise: 0, iterations: 0 });
    await expect(denoise).toHaveValue("0");
    await expect(iterations).toHaveValue("0");
    await expect(seed).toHaveValue(String(Number.MAX_SAFE_INTEGER));
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
