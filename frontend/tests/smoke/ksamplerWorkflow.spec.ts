import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("KSampler sends the seed shown in its field and restores the fixed value", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog" });
  if (await closeTemplates.isVisible()) await closeTemplates.click();
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const samplerId = await page.evaluate(() => {
      const sampler = window.LiteGraph.createNode("FiLKSampler") as {
        id: number;
        pos: [number, number];
      } | null;
      if (!sampler) throw new Error("FiLKSampler is unavailable");
      sampler.pos = [40, 40];
      window.app.graph.add(sampler);
      return sampler.id;
    });

    const panel = page.locator(".fil-ks-root");
    const seed = panel.getByRole("textbox", { name: "🌱 Seed" });
    await expect(seed).toBeVisible();
    await seed.fill("18446744073709551615");
    await seed.press("Enter");
    await expect(seed).toHaveValue("9007199254740991");

    const afterGenerate = panel.getByRole("combobox", { name: "🔁 After generate" });
    await afterGenerate.selectOption("fixed");

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate(async (id) => {
      type Node = {
        id: number;
        widgets: Array<{ name: string; value: unknown }>;
        _filKSamplerState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === id) as Node | undefined;
      if (!node) throw new Error("KSampler did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        seedInput: prompt.output[String(id)]?.inputs.seed,
        seedWidget: node.widgets.find((widget) => widget.name === "seed")?.value,
        afterGenerate: node.widgets.find((widget) => widget.name === "control_after_generate")?.value,
        state: node._filKSamplerState?.nodeState,
      };
    }, samplerId);

    expect(restored.seedInput).toBe(Number.MAX_SAFE_INTEGER);
    expect(restored.seedWidget).toBe(Number.MAX_SAFE_INTEGER);
    expect(restored.afterGenerate).toBe("fixed");
    expect(restored.state).toMatchObject({ seed: Number.MAX_SAFE_INTEGER, control_after_generate: "fixed" });
    await expect(seed).toHaveValue("9007199254740991");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("KSampler loads legacy widget values and links, then saves the Advanced inputs", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog" });
  if (await closeTemplates.isVisible()) await closeTemplates.click();

  try {
    const fixture = await page.evaluate(async () => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
        _filKSamplerState?: { nodeState: Record<string, unknown> };
        removeInput: (index: number) => void;
        connect: (output: number, target: Node, input: number) => unknown;
      };
      const add = (type: string) => {
        const node = window.LiteGraph.createNode(type) as unknown as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        window.app.graph.add(node);
        return node;
      };
      const sampler = add("FiLKSampler");
      const latent = add("EmptyLatentImage");
      const stepCount = add("PrimitiveInt");
      const decode = add("VAEDecode");
      sampler.pos = [420, 160];
      decode.pos = [820, 160];
      const added = new Set(["sigmas", "sampler", "noise", "guider"]);
      const connect = (source: Node, out: number, target: Node, name: string) => {
        const index = target.inputs.findIndex((slot) => slot.name === name);
        if (index < 0 || !source.connect(out, target, index)) throw new Error(`Cannot wire ${name}`);
      };
      connect(latent, 0, sampler, "latent");
      connect(stepCount, 0, sampler, "steps");
      connect(sampler, 3, decode, "samples");
      const values = { seed: 8123, cfg: 2.5, denoise: 0.75, scheduler: "karras", vae_decode: "false" };
      if (!sampler._filKSamplerState) throw new Error("Missing sampler panel state");
      Object.assign(sampler._filKSamplerState.nodeState, values);
      sampler.widgets = sampler.widgets.filter((widget) => !added.has(widget.name));
      for (let slot = sampler.inputs.length - 1; slot >= 0; slot--) {
        if (added.has(sampler.inputs[slot].name)) sampler.removeInput(slot);
      }
      const saved = window.app.graph.serialize?.() as {
        nodes: Array<{ id: number; fil_state?: unknown; widgets_values?: unknown[] }>;
      } | undefined;
      const savedSampler = saved?.nodes.find((node) => String(node.id) === String(sampler.id));
      if (!saved || !savedSampler) {
        throw new Error(`Sampler ${sampler.id} missing from serialized IDs ${saved?.nodes.map((node) => node.id)}`);
      }
      if (!savedSampler.widgets_values?.includes(values.seed)) {
        throw new Error(`Legacy fixture lost its seed: ${JSON.stringify(savedSampler.widgets_values)}`);
      }
      delete savedSampler.fil_state;
      await window.app.loadGraphData?.(saved);
      return { samplerId: sampler.id, latentId: latent.id, stepId: stepCount.id, decodeId: decode.id, values };
    });

    const readPrompt = () => page.evaluate(async ({ samplerId, decodeId }) => {
      const app = window.app as unknown as {
        graph: { _nodes: Array<{ id: number; inputs: Array<{ name: string }> }> };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => item.id === samplerId);
      const { output } = await app.graphToPrompt();
      return {
        sampler: output[String(samplerId)].inputs,
        decode: output[String(decodeId)].inputs,
        hasSigmas: node?.inputs.some((item) => item.name === "sigmas"),
        hasSampler: node?.inputs.some((item) => item.name === "sampler"),
      };
    }, fixture);

    const before = await readPrompt();
    expect(before.hasSigmas).toBe(true);
    expect(before.hasSampler).toBe(true);
    expect(before.sampler).toMatchObject({
      ...fixture.values, latent: [String(fixture.latentId), 0], steps: [String(fixture.stepId), 0],
    });
    expect(before.decode.samples).toEqual([String(fixture.samplerId), 3]);

    const panel = page.locator(".fil-ks-root");
    await panel.getByRole("button", { name: /Advanced/ }).click();
    await panel.locator(".fil-combo-trigger").first().click();
    const list = page.locator(".fil-combo-panel");
    await list.locator("input").fill("linear/euler");
    await list.locator("input").press("Enter");
    await expect(panel.getByRole("textbox", { name: /Eta/ })).toBeEnabled();
    await expect(panel.getByRole("switch", { name: /Bongmath/ })).toBeDisabled();
    expect((await readPrompt()).sampler.sampler_name).toBe("linear/euler");
    const external = await page.evaluate((samplerId) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string }>;
        connect: (output: number, target: Node, input: number) => unknown;
      };
      const graph = window.app.graph as unknown as { _nodes: Node[]; add: (node: Node) => void };
      const sampler = graph._nodes.find((node) => node.id === samplerId);
      if (!sampler) throw new Error("FiL KSampler is unavailable");
      const connect = (type: string, name: string) => {
        const node = window.LiteGraph.createNode(type) as unknown as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        graph.add(node);
        const slot = sampler.inputs.findIndex((input) => input.name === name);
        if (slot < 0 || !node.connect(0, sampler, slot)) throw new Error(`Cannot wire ${name}`);
        return [String(node.id), 0];
      };
      return {
        sigmas: connect("BasicScheduler", "sigmas"),
        sampler: connect("KSamplerSelect", "sampler"),
        noise: connect("RandomNoise", "noise"),
        guider: connect("CFGGuider", "guider"),
      };
    }, fixture.samplerId);
    const saved = await page.evaluate(() => window.app.graph.serialize?.());
    if (!saved) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), saved);
    expect((await readPrompt()).sampler).toMatchObject({
      sampler_name: "linear/euler", ...external,
    });
    await expect(panel.getByRole("textbox", { name: /Steps/ })).toBeDisabled();
    await expect(panel.locator(".fil-combo-trigger").first()).toBeDisabled();
  } finally {
    await closeScratchWorkflow(page);
  }
});
