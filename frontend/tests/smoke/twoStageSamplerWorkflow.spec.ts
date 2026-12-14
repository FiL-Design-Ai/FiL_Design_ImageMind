import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

const samplerWidgetValues = {
  FiLKSampler: {
    seed: 42, steps: 4, cfg: 1.5, denoise: 0.5, eta: 0.5, sampler_name: "euler_ancestral",
    scheduler: "simple", bongmath: false, preview_method: "none", vae_decode: "false",
  },
  FiLTwoStageSamplerV2: {
    seed: 42, handoff_percent: 50, stage1_steps: 4, stage1_cfg: 1.5, stage1_sampler_name: "euler",
    stage1_scheduler: "simple", stage2_steps: 4, stage2_cfg: 1.5, stage2_sampler_name: "euler",
    stage2_scheduler: "simple", final_width: 256, final_height: 192, upscale_method: "bilinear",
    zero_negative_stage2: true, preview_method: "none", settings_mode: "manual", auto_profile: "balanced",
  },
};

for (const [kind, values] of Object.entries(samplerWidgetValues)) {
  test(`${kind} restores graph connections for all execution widgets`, async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);
    try {
      const inputs = await page.evaluate(async ({ kind, values }) => {
        type Node = {
          id: number;
          pos: [number, number];
          inputs: Array<{ name: string; link: number | null }>;
          widgets: Array<{ name: string; value: unknown }>;
          connect(slot: number, target: Node, input: number): unknown;
        };
        const make = (type: string, pos: [number, number]) => {
          const node = window.LiteGraph.createNode(type) as Node;
          node.pos = pos;
          window.app.graph.add(node);
          return node;
        };
        const target = make(kind, [120, 80]);
        if (kind === "FiLTwoStageSamplerV2") {
          const mode = target.widgets.find(widget => widget.name === "settings_mode");
          if (mode) mode.value = "auto";
        }
        for (const [index, [name, value]] of Object.entries(values).entries()) {
          const source = make("PrimitiveNode", [-280, 60 + index * 80]);
          const slot = target.inputs.findIndex(input => input.name === name);
          if (slot < 0) throw new Error(`Missing socket ${name}`);
          source.connect(0, target, slot);
          if (target.inputs[slot].link == null) throw new Error(`Connection refused: ${name}`);
          source.widgets[0].value = value;
        }
        const graph = JSON.parse(JSON.stringify(window.app.graph.serialize?.()));
        await window.app.loadGraphData?.(graph);
        const app = window.app as unknown as {
          graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
        };
        return (await app.graphToPrompt()).output[String(target.id)].inputs;
      }, { kind, values });
      expect(inputs).toMatchObject(values);
      expect(inputs).not.toHaveProperty("control_after_generate");
      if (kind === "FiLTwoStageSamplerV2") {
        const panel = page.locator("[data-fil-stage-panel]");
        await expect(panel.locator("select:disabled")).toHaveCount(7);
        await expect(panel.locator('[role="switch"]:disabled')).toHaveCount(1);
      }
    } finally {
      await closeScratchWorkflow(page);
    }
  });
}

test("Two-Stage Sampler preserves its linked controls, auto profile, and exact seed", async ({ page }) => {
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
      const source = make("FiLSeed", [-360, 40]);
      const sampler = make("FiLTwoStageSamplerV2", [40, 40]);
      const outputSlot = 0; // ComfyUI renders the Seed output as the display name "SEED".
      const inputSlot = sampler.inputs.findIndex((input) => input.name === "stage1_steps");
      if (!source.outputs[outputSlot] || inputSlot < 0) {
        throw new Error(`Missing seed -> stage1_steps socket (inputs: ${sampler.inputs.map((input) => input.name).join(", ")})`);
      }
      source.connect(outputSlot, sampler, inputSlot);
      return { sourceId: source.id, samplerId: sampler.id, outputSlot };
    });

    const panel = page.locator("[data-fil-stage-panel]");
    const seed = panel.getByRole("textbox", { name: "Seed" });
    await expect(seed).toBeVisible();
    await seed.fill("18446744073709551615");
    await seed.press("Enter");
    await expect(seed).toHaveValue("9007199254740991");
    const cycle = panel.locator("[data-seed-mode]");
    for (let i = 0; i < 4 && await cycle.getAttribute("title") !== "fixed"; i++) await cycle.click();
    await expect(cycle).toHaveAttribute("title", "fixed");
    await panel.locator('[data-mode="auto"]').click();
    const profile = panel.locator('[data-field="auto_profile"]');
    await expect(profile).toBeVisible();
    await profile.selectOption("balanced");

    const stage1Steps = panel.locator('[data-field="stage1_steps"]');
    await expect(stage1Steps).toBeDisabled();

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate(async ({ samplerId, sourceId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
        _filTwoStageSamplerState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as Node).id === samplerId) as Node | undefined;
      if (!node) throw new Error("Two-Stage Sampler did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(samplerId)]?.inputs,
        sourceId: String(sourceId),
        linkedSteps: node.inputs.find((input) => input.name === "stage1_steps")?.link,
        widgets: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        state: node._filTwoStageSamplerState?.nodeState,
      };
    }, { samplerId: ids.samplerId, sourceId: ids.sourceId });

    expect(restored.inputs?.seed).toBe(Number.MAX_SAFE_INTEGER);
    expect(restored.inputs?.stage1_steps).toEqual([restored.sourceId, ids.outputSlot]);
    expect(restored.linkedSteps).not.toBeNull();
    expect(restored.widgets).toMatchObject({
      seed: Number.MAX_SAFE_INTEGER,
      control_after_generate: "fixed",
      settings_mode: "auto",
      auto_profile: "balanced",
    });
    expect(restored.state).toMatchObject({
      seed: Number.MAX_SAFE_INTEGER,
      control_after_generate: "fixed",
      settings_mode: "auto",
      auto_profile: "balanced",
    });
    await expect(seed).toHaveValue("9007199254740991");
    await expect(stage1Steps).toBeDisabled();
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
