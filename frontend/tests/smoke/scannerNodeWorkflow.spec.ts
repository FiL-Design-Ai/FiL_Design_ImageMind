import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test.beforeEach(async ({ page }, testInfo) => {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": testInfo.project.name === "nodes2" } });
  });
});

test("Creative freedom is independent of Detail and persists across workflows", async ({ page }, testInfo) => {
  if (testInfo.project.name === "nodes2") {
    await page.route("**/fil_design_imagemind/locale/en", route => route.continue({
      url: route.request().url().replace(/en$/, "ru"),
    }));
  }
  await page.setViewportSize({ width: 1480, height: 1100 });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    type Scanner = {
      id: number;
      _filScannerSeedState: { nodeState: Record<string, unknown> };
    };
    const scene = JSON.stringify({ scene: {
      schema_version: 1, framing: "square", subject: "a café", details: [{ id: "sign", observed: "A red sign." }],
    } });
    const id = await page.evaluate(scene => {
      const node = window.LiteGraph.createNode("FiLOpticScanner") as Scanner;
      window.app.graph.add(node);
      Object.assign(node._filScannerSeedState.nodeState, { scene_map: scene, scene_map_enabled: true });
      window.app.canvas?.centerOnNode?.(node);
      return node.id;
    }, scene);
    const inputs = () => page.evaluate(async id => {
      const app = window.app as unknown as {
        graphToPrompt(): Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      return (await app.graphToPrompt()).output[String(id)].inputs;
    }, id);
    const panel = page.locator(".fil-scanner-root");
    await expect(panel).toBeVisible();
    const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog" });
    if (await closeTemplates.isVisible()) await closeTemplates.click();
    await panel.getByRole("button", { name: /Output|Вывод/i }).click();
    const chips = panel.getByRole("radiogroup", { name: /Creative freedom|Творческая свобода/ });
    const current = chips.locator('[aria-checked="true"]');
    await expect(current).toHaveText(/Auto|Авто/);
    if (testInfo.project.name === "nodes2") await expect(current).toHaveText("Авто");
    const detail = (await inputs()).detail_level;
    const preview = page.waitForResponse(response =>
      response.url().endsWith("/scanner/conflicts") &&
      response.request().postDataJSON()?.options?.creative_freedom === "Reimagine");
    await chips.getByRole("radio", { name: /Reimagine|Переосмыслить/ }).click();
    expect((await preview).ok()).toBe(true);
    expect(await inputs()).toMatchObject({ creative_freedom: "Reimagine", detail_level: detail, scene_map: scene });
    expect(await chips.getByRole("radio").evaluateAll(buttons =>
      buttons.every(button => button.scrollWidth <= button.clientWidth && button.hasAttribute("title"))
    )).toBe(true);
    await panel.screenshot({ path: testInfo.outputPath("creative-freedom.png") });
    await page.evaluate(async () => window.app.loadGraphData?.(JSON.parse(JSON.stringify(window.app.graph.serialize?.()))));
    expect(await inputs()).toMatchObject({ creative_freedom: "Reimagine", detail_level: detail, scene_map: scene });
    await panel.getByRole("button", { name: /Agent & Model|Агент и модель/i }).click();
    await page.evaluate(() => {
      const { canvas, graph } = window.app;
      if (canvas?.ds) canvas.ds.scale = 0.72;
      canvas?.centerOnNode?.(graph._nodes[0]);
      canvas?.setDirty?.(true, true);
    });
    await panel.getByTitle("Video", { exact: true }).click();
    await expect(chips).toHaveCount(0);
    await panel.getByTitle("MiniMax H3 Image", { exact: true }).click();
    await expect(current).toHaveText(/Reimagine|Переосмыслить/);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Optic Scanner shows only the last prompt warnings without saving them", async ({ page }, testInfo) => {
  if (testInfo.project.name === "nodes2") {
    await page.route("**/fil_design_imagemind/locale/en", route => route.continue({
      url: route.request().url().replace(/en$/, "ru"),
    }));
  }
  await page.setViewportSize({ width: 1480, height: 1100 });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    type Scanner = {
      pos: [number, number];
      onExecuted(output: unknown): void;
      _filScannerSeedState: { nodeState: Record<string, unknown> };
    };
    await page.evaluate(() => {
      const node = window.LiteGraph.createNode("FiLOpticScanner") as Scanner;
      node.pos = [150, 100];
      window.app.graph.add(node);
      window.app.canvas?.centerOnNode?.(node);
    });
    const panel = page.locator(".fil-scanner-root");
    await expect(panel).toBeVisible();
    const result = panel.locator(".prompt-check");
    const detail = "ЛУНА";
    for (const withMap of [false, true]) {
      await page.evaluate(({ detail, withMap }) => {
        const [node] = (window.app.graph as unknown as { _nodes: Scanner[] })._nodes;
        const state = node._filScannerSeedState.nodeState;
        state.scene_map_enabled = withMap;
        node.onExecuted({ fil_scanner: [{
          seed: 65,
          prompt_warnings: [{ code: "lettering", detail, frame: 1 }],
          ...(withMap ? { scene_request: state.scene_map, scene_map: "", scene_fragments: [] } : {}),
        }] });
      }, { detail, withMap });
      await expect(result).toContainText(/last prompt|последний промпт/);
      await expect(result).toContainText(/Missing exact lettering|Нет точной надписи/);
      await expect(result).toContainText(detail);
      expect(await page.evaluate(() => JSON.stringify(window.app.graph.serialize?.()))).not.toContain(detail);
      if (!withMap) {
        if (testInfo.project.name === "nodes2") await expect(result).toContainText("Нет точной надписи");
        const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog" });
        if (await closeTemplates.isVisible()) await closeTemplates.click();
        await result.click({ trial: true });
        await panel.screenshot({ path: testInfo.outputPath("prompt-warning.png") });
      }
      await page.evaluate(() => {
        const [node] = (window.app.graph as unknown as { _nodes: Scanner[] })._nodes;
        node.onExecuted({ fil_scanner: [{ seed: 65, prompt_warnings: [] }] });
      });
      await expect(result).toHaveCount(0);
    }
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Optic Scanner exposes text sockets and restores existing wires", async ({ page }) => {
  await page.setViewportSize({ width: 1480, height: 1100 });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const sourceId = await page.evaluate(() => {
      type Scanner = { pos: [number, number]; _filScannerSeedState: { ui: Record<string, unknown> } };
      const node = window.LiteGraph.createNode("FiLOpticScanner") as Scanner;
      node.pos = [150, 100];
      window.app.graph.add(node);
      node._filScannerSeedState.ui.collapsed_custom = false;
      node._filScannerSeedState.ui.collapsed_negative = false;
      window.app.canvas?.centerOnNode?.(node);
      const source = window.LiteGraph.createNode("PrimitiveString") as { id: number; pos: [number, number] };
      source.pos = [-220, 165];
      window.app.graph.add(source);
      return source.id;
    });
    const panel = page.locator(".fil-scanner-root");
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("button", { name: /Additional ports|Дополнительные порты/ })).toHaveCount(0);
    await expect(panel.locator("textarea").first()).toBeVisible();
    const connected = await page.evaluate(async (sourceId) => {
      type Node = {
        id: number;
        inputs: { name: string }[];
        connect(output: number, target: Node, slot: number): void;
      };
      const app = window.app as unknown as {
        graph: { _nodes: Node[] };
        graphToPrompt(): Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const [scanner, source] = app.graph._nodes;
      if (source.id !== sourceId) throw new Error("Missing scratch source");
      const names = ["prompt", "negative_prompt", "custom_style"];
      for (const name of names) {
        const index = scanner.inputs.findIndex(input => input.name === name);
        if (index < 0) throw new Error("Missing socket " + name);
        source.connect(0, scanner, index);
      }
      const inputs = (await app.graphToPrompt()).output[String(scanner.id)].inputs;
      return names.map(name => inputs[name]);
    }, sourceId);
    expect(connected).toEqual(Array(3).fill([String(sourceId), 0]));
    await expect(panel.locator(".is-linked textarea").first()).toBeVisible();

    type StoredGraph = {
      nodes: { id: number; type: string; inputs?: { name: string }[]; outputs?: { name: string }[] }[];
      links: [number, number, number, number, number, string][];
    };
    const endpoints = (graph: StoredGraph) => {
      const nodes = new Map(graph.nodes.map(node => [String(node.id), node]));
      return graph.links.map(([id, source, output, target, input]) => [
        id, source, nodes.get(String(source))?.outputs?.[output]?.name,
        target, nodes.get(String(target))?.inputs?.[input]?.name,
      ]).sort((a, b) => Number(a[0]) - Number(b[0]));
    };
    for (const filename of ["fil-image-to-prompt.json", "fil-text-prompt-studio.json"]) {
      const graph = JSON.parse(readFileSync(new URL(`../../../example_workflows/${filename}`, import.meta.url), "utf8")) as StoredGraph;
      const restored = await page.evaluate(async (graph) => {
        await window.app.loadGraphData?.(graph);
        return JSON.parse(JSON.stringify(window.app.graph.serialize?.())) as typeof graph;
      }, graph);
      expect(endpoints(restored)).toEqual(endpoints(graph));
    }
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Optic Scanner sends Image Prose Text without a version selector", async ({ page }) => {
  await page.setViewportSize({ width: 1480, height: 1100 });
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await openBlankWorkflow(page);
  const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog" });
  if (await closeTemplates.isVisible()) await closeTemplates.click();
  try {
    const id = await page.evaluate(() => {
      const node = window.LiteGraph.createNode("FiLOpticScanner") as { id: number; pos: [number, number] };
      node.pos = [40, 40];
      window.app.graph.add(node);
      return node.id;
    });
    const panel = page.locator(".fil-scanner-root");
    await expect(panel).toBeVisible();
    await panel.getByRole("button", { name: /Agent & Model|Агент и модель/i }).click();
    for (const profile of ["FLUX", "Z-Image Turbo", "Krea 2", "MiniMax H3 Image", "Prose (DiT)"]) {
      await panel.getByTitle(profile, { exact: true }).click();
      const queuedProfile = await page.evaluate(async (id) => {
        const app = window.app as unknown as { graphToPrompt: () => Promise<{ output: Record<string, { inputs: { model_type: string } }> }> };
        return (await app.graphToPrompt()).output[String(id)]?.inputs.model_type;
      }, id);
      expect(queuedProfile).toBe(profile);
    }
    await expect(panel.getByRole("button", { name: "Legacy", exact: true })).toHaveCount(0);
    await expect(panel.getByRole("button", { name: "V3", exact: true })).toHaveCount(0);
    const text = "A small bakery in blue twilight.";
    const prompt = panel.locator(".fil-w-textarea").first();
    await prompt.fill(text);
    const saved = await page.evaluate(() => JSON.parse(JSON.stringify(window.app.graph.serialize?.())));
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), saved);
    await expect(prompt).toHaveValue(text);
    const inputs = await page.evaluate(async (id) => {
      const app = window.app as unknown as { graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }> };
      return (await app.graphToPrompt()).output[String(id)]?.inputs;
    }, id);
    expect(inputs).toMatchObject({ model_type: "Prose (DiT)", response_format: "text", prompt: text });
    expect(inputs).not.toHaveProperty("contract_version");
  } finally {
    await closeScratchWorkflow(page).catch(() => {});
  }
});

test("Optic Scanner queues a CLIP link and switches back to Provider Loader", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  const templates = page.getByRole("dialog").getByRole("button", { name: "Close dialog" });
  if (await templates.isVisible()) await templates.click();
  const ids = await page.evaluate(() => {
    type Node = {
      id: number;
      pos: [number, number];
    };
    const loader = window.LiteGraph.createNode("CLIPLoader") as Node;
    const scanner = window.LiteGraph.createNode("FiLOpticScanner") as Node;
    const provider = window.LiteGraph.createNode("FiLProviderLoader") as Node;
    loader.pos = [560, 40];
    scanner.pos = [40, 40];
    provider.pos = [560, 240];
    window.app.graph.add(loader);
    window.app.graph.add(scanner);
    window.app.graph.add(provider);
    return { loader: loader.id, scanner: scanner.id, provider: provider.id };
  });
  try {
    const panel = page.locator(".fil-scanner-root");
    await expect(panel).toBeVisible();
    const links = await page.evaluate(async ({ loader, scanner, provider }) => {
      type Node = {
        id: number;
        inputs: {name: string}[];
        connect(out: number, node: Node, slot: number): void;
        disconnectInput(slot: number): void;
      };
      const graph = window.app as unknown as {
        graph: { _nodes: Node[] };
        graphToPrompt(): Promise<{output: Record<string, {inputs: Record<string, unknown>}>}>;
      };
      const get = (id: number) => graph.graph._nodes.find(n => n.id === id)!;
      const target = get(scanner);
      const clip = target.inputs.findIndex(i => i.name === "clip");
      const config = target.inputs.findIndex(i => i.name === "config");
      const inputs = async () => (await graph.graphToPrompt()).output[String(scanner)].inputs;
      get(provider).connect(0, target, config);
      get(loader).connect(0, target, clip);
      const before = await inputs();
      target.disconnectInput(clip);
      const after = await inputs();
      return [before.clip, after.clip ?? null, after.config];
    }, ids);
    expect(links).toEqual([[String(ids.loader), 0], null, [String(ids.provider), 0]]);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Optic Scanner preserves prompt and seed in real ComfyUI queue data", async ({ page }) => {
  await page.setViewportSize({ width: 1480, height: 1100 });
  // Keep this smoke local: Scanner's Provider Loader only needs a model-list
  // response to construct a workflow, so no configured provider is contacted.
  await page.route("**/fil_design_imagemind/models/**", (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({
      models: [], status: "offline", message: "Offline smoke fixture",
      vision_models: [], nsfw_models: [], verified_models: [], audio_models: [],
    }),
  }));

  await page.goto("/");
  await openBlankWorkflow(page);
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const scannerId = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };

      // Keep Scanner clear of ComfyUI's bottom-right minimap overlay.
      const scanner = make("FiLOpticScanner", [40, 40]);
      const provider = make("FiLProviderLoader", [560, 40]);
      const configSlot = scanner.inputs.findIndex((input) => input.name === "config");
      if (configSlot < 0) throw new Error("Optic Scanner has no Provider Loader input");
      provider.connect(0, scanner, configSlot);
      return scanner.id;
    });

    const promptField = page.locator(".fil-scanner-root textarea").first();
    await expect(promptField).toBeVisible();
    await promptField.fill("smoke-test: a red bicycle at dusk");
    const scannerPanel = page.locator(".fil-scanner-root");
    const seedField = scannerPanel.locator(".fil-w-seedrow-field");
    await expect(seedField).toBeVisible();
    await scannerPanel.locator(".fil-review-seed-mode").click();
    await page.getByRole("dialog", { name: "Seed" }).getByRole("button", { name: "New fixed", exact: true }).click();
    await seedField.fill("0");

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);
    await expect(promptField).toHaveValue("smoke-test: a red bicycle at dusk");
    await expect(seedField).toHaveValue("0");

    const restored = await page.evaluate(async (id) => {
      type NodeLike = {
        id: number;
        widgets: Array<{ name: string; value: unknown }>;
        _filScannerSeedState?: { nodeState: Record<string, unknown> };
      };
      const graph = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = graph.graph._nodes.find((item) => (item as NodeLike).id === id) as NodeLike | undefined;
      if (!node) throw new Error("Optic Scanner did not return after workflow reload");
      const prompt = await graph.graphToPrompt();
      return {
        inputs: prompt.output[String(id)]?.inputs,
        widgetSeed: node.widgets.find((widget) => widget.name === "seed")?.value,
        controlAfterGenerate: node.widgets.find((widget) => widget.name === "control_after_generate")?.value,
        mode: node._filScannerSeedState?.nodeState.seed_mode,
      };
    }, scannerId);

    expect(restored.inputs).toMatchObject({
      prompt: "smoke-test: a red bicycle at dusk",
      seed: 0,
    });
    expect(restored.widgetSeed).toBe(0);
    expect(restored.controlAfterGenerate).toBe("fixed");
    expect(restored.mode).toBe("fixed");

    const queuedSeeds = await page.evaluate(async (id) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (number: number, batchCount: number) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      const captured: number[] = [];
      app.api.queuePrompt = (...args) => {
        const output = (args[1] as { output: Record<string, { inputs: Record<string, unknown> }> }).output;
        const seed = output[String(id)]?.inputs.seed;
        if (typeof seed !== "number") throw new Error("Scanner seed is missing from queue data");
        captured.push(seed);
        return { prompt_id: "scanner-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return captured;
    }, scannerId);

    expect(queuedSeeds).toEqual([0, 0]);
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);

    await scannerPanel.locator(".fil-review-seed-mode").click();
    await page.getByRole("dialog", { name: "Seed" }).getByRole("button", { name: "Random", exact: true }).click();
    const randomRun = await page.evaluate(async (id) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (number: number, batchCount: number) => Promise<unknown>;
        graph: { _nodes: unknown[] };
      };
      const node = app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
      };
      const seedWidget = node.widgets.find((widget) => widget.name === "seed");
      const initialSeed = seedWidget?.value;
      const original = app.api.queuePrompt;
      const captured: number[] = [];
      app.api.queuePrompt = (...args) => {
        const output = (args[1] as { output: Record<string, { inputs: Record<string, unknown> }> }).output;
        const seed = output[String(id)]?.inputs.seed;
        if (typeof seed !== "number") throw new Error("Scanner seed is missing from queue data");
        captured.push(seed);
        return { prompt_id: "scanner-random-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
        const afterFirst = seedWidget?.value;
        await app.queuePrompt(0, 1);
        const afterSecond = seedWidget?.value;
        return { captured, initialSeed, afterFirst, afterSecond };
      } finally {
        app.api.queuePrompt = original;
      }
    }, scannerId);

    expect(randomRun.captured).toEqual([randomRun.initialSeed, randomRun.afterFirst]);
    expect(randomRun.initialSeed).toBeGreaterThan(0);
    expect(randomRun.afterFirst).toBeGreaterThan(0);
    expect(randomRun.afterSecond).toBeGreaterThan(0);
    expect(randomRun.afterSecond).not.toBe(randomRun.afterFirst);

    const lastRunSeed = randomRun.captured[1];
    await page.evaluate(({ id, seed }) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        onExecuted?: (output: Record<string, unknown>) => unknown;
      } | undefined;
      if (!node?.onExecuted) throw new Error("Optic Scanner execution hook is unavailable");
      node.onExecuted({ fil_scanner: [{ seed }] });
    }, { id: scannerId, seed: lastRunSeed });
    await scannerPanel.locator(".fil-review-seed-mode").click();
    await page.getByRole("dialog", { name: "Seed" }).getByRole("button", { name: "Use last", exact: true }).click();
    await expect(seedField).toHaveValue(String(lastRunSeed));
    const reused = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
        _filScannerSeedState?: { lastRunSeed?: number | null; nodeState: Record<string, unknown> };
      };
      const saved = window.app.graph.serialize?.() as {
        nodes?: Array<{ id: number | string; fil_state?: { lastRunSeed?: number | null } }>;
      } | undefined;
      return {
        seed: node.widgets.find((widget) => widget.name === "seed")?.value,
        control: node.widgets.find((widget) => widget.name === "control_after_generate")?.value,
        lastRunSeed: node._filScannerSeedState?.lastRunSeed,
        mode: node._filScannerSeedState?.nodeState.seed_mode,
        persistedLastRunSeed: saved?.nodes?.find((item) => String(item.id) === String(id))?.fil_state?.lastRunSeed,
      };
    }, scannerId);
    expect(reused).toMatchObject({
      seed: lastRunSeed,
      control: "fixed",
      lastRunSeed,
      mode: "fixed",
      persistedLastRunSeed: lastRunSeed,
    });

    const legacySeed = await page.evaluate(async (id) => {
      type Node = {
        id: number; pos: [number, number]; inputs: Array<{ name: string; link: number | null }>;
        connect(slot: number, target: Node, input: number): unknown;
        onConnectInput?: () => boolean;
      };
      const sourceType = window.LiteGraph.registered_node_types.PixaromaSeed ? "PixaromaSeed" : "FiLSeed";
      const source = window.LiteGraph.createNode(sourceType) as Node;
      const scanner = (window.app.graph._nodes as Node[]).find((node) => node.id === id)!;
      source.pos = [-300, 120];
      window.app.graph.add(source);
      const slot = scanner.inputs.findIndex((input) => input.name === "seed");
      if (slot < 0) throw new Error("Optic Scanner seed slot is missing from the saved input layout");
      const accepted = Boolean(source.connect(0, scanner, slot));
      const saved = window.app.graph.serialize?.();
      await window.app.loadGraphData?.(saved);
      const app = window.app as unknown as {
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const prompt = await app.graphToPrompt();
      const restoredScanner = (window.app.graph._nodes as Node[]).find((node) => node.id === id)!;
      return {
        accepted,
        sourceId: String(source.id),
        seed: prompt.output[String(id)]?.inputs.seed,
        hasSeedLink: restoredScanner.inputs.some((input) => input.name === "seed" && input.link != null),
      };
    }, scannerId);
    expect(legacySeed).toMatchObject({ accepted: true, seed: [legacySeed.sourceId, 0], hasSeedLink: true });
    await expect(seedField).toBeDisabled();
    await page.evaluate(id => {
      type Node = { id: number; inputs: { name: string }[]; disconnectInput(index: number): void };
      const node = (window.app.graph._nodes as Node[]).find(n => n.id === id)!;
      node.disconnectInput(node.inputs.findIndex(i => i.name === "seed"));
    }, scannerId);
    await expect(seedField).toBeEnabled();
    await expect(seedField).toHaveValue(String(lastRunSeed));
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
