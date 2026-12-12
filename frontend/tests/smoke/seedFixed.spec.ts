import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("SEED fixed value survives workflow reload and stays stable in queued prompts", async ({ page }, testInfo) => {
  // Load the worktree bundle into the live host without replacing installed files.
  if (process.env.FIL_SMOKE_DIST) {
    await page.route("**/extensions/FiL_Design_ImageMind/fil_design_imagemind.js*", (route) =>
      route.fulfill({ path: resolve(process.env.FIL_SMOKE_DIST!, "fil_design_imagemind.js"), contentType: "text/javascript" }));
  }

  await page.goto("/");
  await openBlankWorkflow(page);

  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: number[];
        inputs: Array<{ name: string; link?: number | null }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: number[]) => {
        const node = window.LiteGraph.createNode(type) as Node;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };

      const source = make("FiLSeed", [40, 40]);
      const sampler = make("FiLKSampler", [560, 40]);
      const seedSlot = sampler.inputs.findIndex((input) => input.name === "seed");
      if (seedSlot < 0) throw new Error("FiLKSampler has no seed input");
      source.connect(0, sampler, seedSlot);
      return { source: source.id, sampler: sampler.id };
    });

    const seedInput = page.locator(".fil-seed-display");
    await expect(seedInput).toBeVisible();
    await expect(seedInput).toHaveValue("random");
    await page.screenshot({ path: testInfo.outputPath("01-seed-random.png") });
    await page.locator(".fil-seed-actions button").nth(2).click();
    await seedInput.fill("424242");
    await expect(seedInput).toHaveValue("424242");
    // The backend accepts uint64, but JS numbers cannot represent every value
    // in that range. The UI deliberately stops at the largest safe integer.
    await seedInput.fill("18446744073709551615");
    await expect(seedInput).toHaveValue("9007199254740991");
    await seedInput.fill("424242");
    await expect(seedInput).toHaveValue("424242");
    await page.screenshot({ path: testInfo.outputPath("seed-fixed.png") });

    const widgetState = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
      };
      return Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value]));
    }, ids.source);
    expect(widgetState.seed).toBe(424242);
    expect(widgetState.control_after_generate).toBe("fixed");

    const savedGraph = await page.evaluate(() => {
      const app = window.app as unknown as { graph: { serialize: () => unknown } };
      return app.graph.serialize();
    });
    await page.evaluate(async (graph) => {
      const app = window.app as unknown as { loadGraphData: (data: unknown) => Promise<void> };
      await app.loadGraphData(graph);
    }, savedGraph);
    await expect(seedInput).toHaveValue("424242");

    const restoredWidgetState = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
      };
      return Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value]));
    }, ids.source);
    expect(restoredWidgetState.seed).toBe(424242);
    expect(restoredWidgetState.control_after_generate).toBe("fixed");
    await page.screenshot({ path: testInfo.outputPath("03-seed-restored.png") });

    const queuedInputs = await page.evaluate(async (ids) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      const captured: Array<Record<string, Record<string, unknown>>> = [];
      app.api.queuePrompt = (...args) => {
        captured.push((args[1] as { output: Record<string, Record<string, unknown>> }).output);
        return { prompt_id: "seed-fixed-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return captured.map((output) => ({
        sourceSeed: (output[String(ids.source)] as { inputs: Record<string, unknown> }).inputs.seed,
        samplerSeed: (output[String(ids.sampler)] as { inputs: Record<string, unknown> }).inputs.seed,
      }));
    }, ids);

    expect(queuedInputs).toHaveLength(2);
    expect(queuedInputs).toEqual([
      { sourceSeed: 424242, samplerSeed: [String(ids.source), 0] },
      { sourceSeed: 424242, samplerSeed: [String(ids.source), 0] },
    ]);

    const randomId = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: number[];
        inputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: number[]) => {
        const node = window.LiteGraph.createNode(type) as Node;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const source = make("FiLSeed", [40, 520]);
      const sampler = make("FiLKSampler", [560, 520]);
      const seedSlot = sampler.inputs.findIndex((input) => input.name === "seed");
      if (seedSlot < 0) throw new Error("FiLKSampler has no seed input");
      source.connect(0, sampler, seedSlot);
      return source.id;
    });
    const firstRandomRun = await page.evaluate(async (id) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
        graph: { _nodes: unknown[] };
      };
      const node = app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
      };
      const seedWidget = node.widgets.find((widget) => widget.name === "seed");
      const widgetBeforeQueue = seedWidget?.value;
      const original = app.api.queuePrompt;
      const queuedSeeds: unknown[] = [];
      app.api.queuePrompt = (...args) => {
        const output = (args[1] as { output: Record<string, { inputs: Record<string, unknown> }> }).output;
        queuedSeeds.push(output[String(id)].inputs.seed);
        return { prompt_id: "seed-random-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
        await app.queuePrompt(0, 1);
      }
      finally { app.api.queuePrompt = original; }
      return { queuedSeeds, widgetBeforeQueue };
    }, randomId);
    expect(firstRandomRun.queuedSeeds).toHaveLength(2);
    expect(firstRandomRun.queuedSeeds[0]).toBe(firstRandomRun.widgetBeforeQueue);
    expect(firstRandomRun.queuedSeeds[0]).toBeGreaterThan(0);
    expect(firstRandomRun.queuedSeeds[1]).not.toBe(firstRandomRun.queuedSeeds[0]);

    await page.evaluate(({ id, executedSeed }) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        onExecuted(output: { fil_seed: string[] }): void;
      };
      node.onExecuted({ fil_seed: [String(executedSeed)] });
    }, { id: randomId, executedSeed: firstRandomRun.queuedSeeds[1] });
    const completedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), completedGraph);
    const randomPanel = page.locator(".fil-seed-actions").last();
    await randomPanel.getByRole("button", { name: "♻️" }).click();
    await expect(page.locator(".fil-seed-display").last()).toHaveValue(String(firstRandomRun.queuedSeeds[1]));
  } finally {
    await closeScratchWorkflow(page);
  }
});
