import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, expectInputTextToFit, expectRestoredWidgetLinks, openBlankWorkflow } from "./comfyWindow";

test("Noise Control restores connections and locks the linked Variation toggle", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await expectRestoredWidgetLinks(page, "FiLNoiseControl", {
      rng_source: "gpu", add_seed_noise: true, seed: 741, weight: 0.25,
    }, { add_seed_noise: false });
    const panel = page.locator(".fil-nsc-root");
    const toggle = panel.getByRole("switch", { name: /^🌱 (Variation|Вариация)$/ });
    const seed = panel.getByRole("textbox", { name: /^🌱 (Variation seed|Сид вариации)$/ });
    const weight = panel.getByRole("slider", { name: /^⚖️ (Variation weight|Сила вариации)$/ });
    await expect(toggle).toBeDisabled();
    await expect(toggle).toBeChecked();
    await expect(seed).toBeDisabled();
    await expect(seed).toHaveValue("741");
    await expect(weight).toBeDisabled();
    await expect(weight).toHaveValue("0.25");
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Noise Control keeps its script link, seed controls, and cache-safe off state", async ({ page }) => {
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
      const noise = make("FiLNoiseControl", [-360, 40]);
      const sampler = make("FiLKSampler", [40, 40]);
      const outputSlot = noise.outputs.findIndex((output) => output.name === "script");
      const inputSlot = sampler.inputs.findIndex((input) => input.name === "script");
      if (outputSlot < 0 || inputSlot < 0) throw new Error("Missing Noise Control -> KSampler script socket");
      noise.connect(outputSlot, sampler, inputSlot);
      return { noiseId: noise.id, samplerId: sampler.id, outputSlot };
    });

    const panel = page.locator(".fil-nsc-root");
    const seed = panel.getByRole("textbox", { name: /^🌱 (Variation seed|Сид вариации)$/ });
    await seed.fill("18446744073709551615");
    await seed.press("Enter");
    await expect(seed).toHaveValue("9007199254740991");
    await expectInputTextToFit(seed);
    const afterGenerate = panel.getByRole("combobox", { name: /^🔁 (After generate|После генерации)$/ });
    await afterGenerate.selectOption("increment");
    await panel.getByRole("button", { name: /GPU/ }).click();

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate(async ({ noiseId, samplerId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
        _filNoiseControlState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === noiseId) as Node | undefined;
      if (!node) throw new Error("Noise Control did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        scriptLink: prompt.output[String(samplerId)]?.inputs.script,
        widgetValues: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        state: node._filNoiseControlState?.nodeState,
      };
    }, { noiseId: ids.noiseId, samplerId: ids.samplerId });

    expect(restored.scriptLink).toEqual([String(ids.noiseId), ids.outputSlot]);
    expect(restored.widgetValues).toMatchObject({
      rng_source: "gpu",
      add_seed_noise: true,
      seed: Number.MAX_SAFE_INTEGER,
      control_after_generate: "increment",
    });
    expect(restored.state).toMatchObject({
      rng_source: "gpu",
      add_seed_noise: true,
      seed: Number.MAX_SAFE_INTEGER,
      control_after_generate: "increment",
    });

    const toggle = panel.getByRole("switch", { name: /^🌱 (Variation|Вариация)$/ });
    await toggle.click();
    const offState = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
      };
      return Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value]));
    }, ids.noiseId);
    expect(offState.add_seed_noise).toBe(false);
    expect(offState.control_after_generate).toBe("fixed");

    const offGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!offGraph) throw new Error("ComfyUI graph serializer is unavailable after disabling variation");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), offGraph);
    const offRestored = await page.evaluate(async ({ noiseId, samplerId }) => {
      type Node = {
        id: number;
        widgets: Array<{ name: string; value: unknown }>;
        _filNoiseControlState?: { nodeState: Record<string, unknown>; ui: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === noiseId) as Node | undefined;
      if (!node) throw new Error("Noise Control did not return after saving the off state");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(noiseId)]?.inputs,
        samplerScript: prompt.output[String(samplerId)]?.inputs.script,
        widgetValues: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        state: node._filNoiseControlState?.nodeState,
        ui: node._filNoiseControlState?.ui,
      };
    }, { noiseId: ids.noiseId, samplerId: ids.samplerId });
    expect(offRestored.inputs?.seed).toBe(Number.MAX_SAFE_INTEGER);
    expect(offRestored.widgetValues).toMatchObject({ add_seed_noise: false, control_after_generate: "fixed" });
    expect(offRestored.state).toMatchObject({ add_seed_noise: false, control_after_generate: "fixed" });
    expect(offRestored.ui).toMatchObject({ variationAfterGenerate: "increment" });
    expect(offRestored.samplerScript).toEqual([String(ids.noiseId), ids.outputSlot]);

    await toggle.click();
    await expect(afterGenerate).toHaveValue("increment");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
