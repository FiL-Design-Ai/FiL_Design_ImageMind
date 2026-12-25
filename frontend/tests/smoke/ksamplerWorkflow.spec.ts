import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test.beforeEach(async ({ page }, testInfo) => {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": testInfo.project.name === "nodes2",
    } });
  });
});

test("KSampler accepts a wire at Steps on first pan from offscreen", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await page.evaluate(async () => {
      const canvas = window.app.canvas!;
      const ds = canvas.ds as typeof canvas.ds & { stopAnimation(): void; changeScale(scale: number): void; offset: number[] };
      ds.stopAnimation();
      ds.changeScale(1);
      ds.offset[0] = ds.offset[1] = 0;
      for (const type of ["FiLKSampler", "PrimitiveInt"]) {
        const node = window.LiteGraph.createNode(type) as { pos: number[] };
        node.pos = type === "FiLKSampler" ? [4550, 160] : [4180, 315];
        window.app.graph.add(node);
      }
      // Let the widgets mount outside the viewport before panning.
      for (let i = 0; i < 30; i++) await new Promise(requestAnimationFrame);
      ds.offset[0] = -4000;
      canvas.setDirty!(true, true);
    });
    const steps = page.locator('.fil-ks-root [data-fil-field="steps"]');
    await expect(steps).toBeVisible();
    const points = await steps.evaluate(field => {
      const canvas = window.app.canvas!;
      const rect = canvas.canvas!.getBoundingClientRect();
      const [dx, dy] = canvas.ds!.offset!;
      const [sampler, source] = window.app.graph._nodes as [
        { pos: number[] }, { getOutputPos(index: number): number[] },
      ];
      const [x, y] = source.getOutputPos(0);
      const row = field.getBoundingClientRect();
      return { x: rect.left + dx + x, y: rect.top + dy + y,
        targetX: rect.left + dx + sampler.pos[0], targetY: row.top + row.height / 2 };
    });
    const sourceHit = await page.evaluate(({ x, y }) => {
      const hit = document.elementFromPoint(x, y);
      const source = window.app.graph._nodes[1] as { id: string | number };
      const key = '[data-slot-key="' + source.id + '-out-0"]';
      const dot = hit?.closest('[data-part="slot-dot"]');
      const slot = hit?.closest(key) ?? dot?.querySelector(key);
      return {
        ready: hit === window.app.canvas!.canvas || Boolean(slot),
        target: hit?.outerHTML.slice(0, 250),
      };
    }, points);
    expect(sourceHit.ready, "Pointer at PrimitiveInt output hits " + sourceHit.target).toBe(true);
    await page.mouse.move(points.x, points.y);
    await page.mouse.down();
    await page.mouse.move(points.targetX, points.targetY, { steps: 18 });
    await page.mouse.up();
    await expect.poll(() => page.evaluate(() => {
      const sampler = window.app.graph._nodes[0] as {
        inputs: { name: string }[]; isInputConnected(index: number): boolean;
      };
      return sampler.inputs.filter((_, i) => sampler.isInputConnected(i)).map(s => s.name);
    })).toEqual(["steps"]);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("KSampler sends the seed shown in its field and restores the fixed value", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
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
    const seed = panel.getByRole("textbox", { name: /Seed|Сид/ });
    await expect(seed).toBeVisible();
    await seed.fill(String(Number.MAX_SAFE_INTEGER));
    await seed.press("Enter");
    await seed.fill("18446744073709551615");
    await seed.press("Enter");
    await expect(seed).toHaveValue(String(Number.MAX_SAFE_INTEGER));

    await panel.locator(".fil-ks-seed-mode .fil-combo-trigger").click();
    await page.getByRole("option", { name: /Fixed Value|Фиксирован/ }).click();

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

test("KSampler loads legacy widget values and links, then saves the Advanced inputs", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1600, height: 1440 });
  await page.goto("/");
  await openBlankWorkflow(page);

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
      const added = new Set([
        "sigmas", "sampler", "noise", "guider", "add_noise", "start_at_step", "end_at_step", "keep_leftover_noise",
      ]);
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
      add_noise: true, start_at_step: 0, end_at_step: -1, keep_leftover_noise: true,
    });
    expect(before.decode.samples).toEqual([String(fixture.samplerId), 3]);

    const panel = page.locator(".fil-ks-root");
    await page.evaluate((id) => {
      const sampler = window.app.graph._nodes.find(node => (node as { id: number }).id === id);
      if (sampler) window.app.canvas?.centerOnNode?.(sampler);
    }, fixture.samplerId);
    await panel.getByRole("button", { name: /Advanced|Дополнительно/ }).click();
    if (testInfo.project.name === "nodes2") {
      const row = page.locator('.lg-node:has(.fil-ks-root) [data-widget-name="start_at_step"]');
      await expect(row.locator('[data-part="row-slot"]')).toBeAttached();
      await expect(row.locator("input:visible")).toHaveCount(0);
    }
    await panel.getByRole("switch", { name: /Add noise|Добавить шум/ }).click();
    await panel.getByRole("switch", { name: /Keep leftover noise|Сохранить остаточный шум/ }).click();
    const startStep = panel.getByRole("textbox", { name: /Start step|Начальный шаг/ });
    const endStep = panel.getByRole("textbox", { name: /End step|Конечный шаг/ });
    await startStep.fill("2");
    await startStep.press("Enter");
    await endStep.fill("9");
    await endStep.press("Enter");
    await testInfo.attach("KSampler Advanced", {
      body: await panel.screenshot(), contentType: "image/png",
    });
    await panel.locator(".fil-ks-choice .fil-combo-trigger").first().click();
    const list = page.getByRole("listbox");
    await list.getByRole("option", { name: "linear/euler", exact: true }).click();
    await expect(panel.getByRole("textbox", { name: /Eta|Эта/ })).toBeEnabled();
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
      add_noise: false, start_at_step: 2, end_at_step: 9, keep_leftover_noise: false,
    });
    await expect(panel.getByRole("slider", { name: /Steps|Шаги/ })).toBeDisabled();
    await expect(panel.locator(".fil-ks-choice .fil-combo-trigger").first()).toBeDisabled();
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("KSampler replaces the live frame with the decoded output", async ({ page }, testInfo) => {
  // Exercise the real host event handlers without scheduling GPU work.
  const jobId = "fil-preview-test";
  await page.route("**/prompt", route => route.fulfill({ json: { prompt_id: jobId, number: 1, node_errors: {} } }));
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const { id, png } = await page.evaluate(async jobId => {
      const app = window.app as typeof window.app & {
        api: EventTarget;
        queuePrompt(position: number, count: number): Promise<void>;
      };
      const node = window.LiteGraph.createNode("FiLKSampler") as { id: number; pos: number[] };
      node.pos = [300, 150];
      app.graph.add(node);
      app.canvas?.centerOnNode?.(node);
      await app.queuePrompt(0, 1);
      const id = String(node.id);
      const canvas = document.createElement("canvas");
      canvas.width = 512;
      canvas.height = 241;
      const blob = await new Promise(resolve => canvas.toBlob(resolve));
      app.api.dispatchEvent(new CustomEvent("execution_start", { detail: { prompt_id: jobId } }));
      // Classic needs the active node before it can attach the live preview.
      app.api.dispatchEvent(new CustomEvent("executing", { detail: id }));
      const live = () => app.api.dispatchEvent(new CustomEvent("b_preview_with_metadata", {
        detail: { jobId, nodeId: id, displayNodeId: id, blob },
      }));
      live();
      window.addEventListener("fil-test-next-frame", live, { once: true });
      canvas.width = 1024;
      canvas.height = 482;
      return { id, png: canvas.toDataURL().split(",")[1] };
    }, jobId);
    await page.route("**/view?*fil-preview-test.png*", route =>
      route.fulfill({ contentType: "image/png", body: Buffer.from(png, "base64") }));
    const widths = () => page.evaluate(({ id, vue }) => {
      if (vue) {
        return Array.from(document.querySelectorAll<HTMLImageElement>(
          `.lg-node[data-node-id="${id}"] img`,
        )).filter(img => img.getClientRects().length && img.naturalWidth >= 512).map(img => img.naturalWidth);
      }
      const node = window.app.graph._nodes[0] as { imgs?: HTMLImageElement[] };
      return node.imgs?.map(img => img.naturalWidth);
    }, { id, vue: testInfo.project.name === "nodes2" });
    await expect.poll(widths).toEqual([512]);
    const finish = () => page.evaluate(({ id, jobId }) => {
      const { api } = window.app as unknown as { api: EventTarget };
      api.dispatchEvent(new CustomEvent("executed", { detail: {
        prompt_id: jobId, node: id, display_node: id,
        output: { images: [{ filename: "fil-preview-test.png", subfolder: "", type: "temp" }] },
      } }));
    }, { id, jobId });
    await finish();
    await expect.poll(widths).toEqual([1024]);
    await page.evaluate(() => window.dispatchEvent(new Event("fil-test-next-frame")));
    await expect.poll(widths).toEqual([512]);
    await finish();
    await page.evaluate(jobId => {
      const { api } = window.app as unknown as { api: EventTarget };
      api.dispatchEvent(new CustomEvent("execution_success", { detail: { prompt_id: jobId } }));
    }, jobId);
    await expect.poll(widths).toEqual([1024]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
