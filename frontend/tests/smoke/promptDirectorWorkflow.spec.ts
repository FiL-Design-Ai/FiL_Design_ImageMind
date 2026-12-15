import { expect, test, type Locator } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test.use({ viewport: { width: 1760, height: 1180 } });

async function openSettings(panel: Locator) {
  const toggle = panel.getByRole("button", { name: "Additional settings" });
  await expect(toggle).toBeVisible();
  if (await toggle.getAttribute("aria-expanded") !== "true") await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await panel.evaluate(async root => {
    await document.fonts.ready;
    await Promise.allSettled(root.getAnimations({ subtree: true })
      .filter(effect => effect.effect?.getTiming().iterations !== Infinity)
      .map(effect => effect.finished));
  });
}

test.beforeEach(async ({ page }, testInfo) => {
  const templates = page.getByRole("dialog").filter({ has: page.getByRole("heading", { name: "Templates", exact: true }) });
  await page.addLocatorHandler(templates, async (dialog) => {
    await dialog.getByRole("button", { name: "Close dialog", exact: true }).click();
  });
  await page.route("**/settings", async (route) => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(),
      "Comfy.VueNodes.Enabled": testInfo.project.name === "nodes2",
      "Comfy.Templates.HasOpenedLibrary": true,
      "Comfy.Locale": "en",
      "FiL_Design_ImageMind.Language": "English",
    } });
  });
});

test("Prompt Director previews Expand and optionally all instruction edits", async ({ page }) => {
  const original = 'Keep two cups and the sign "CAFÉ". No steam.';
  const proposal = 'Frame two cups beside a sign reading "CAFÉ". Keep the air clear, with no steam.';
  const requests: Record<string, unknown>[] = [];
  await page.route("**/fil_design_imagemind/models/**", (route) =>
    route.fulfill({ json: { models: [], status: "offline" } }));
  await page.route("**/fil_design_imagemind/director_assist", (route) => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ json: { result: proposal } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await page.evaluate(() => {
      type Node = {
        pos: [number, number]; inputs: { name: string }[]; widgets: { name: string; value: unknown }[];
        connect(output: number, target: Node, input: number): unknown;
      };
      const provider = window.LiteGraph.createNode("FiLProviderLoader") as Node;
      const passthrough = window.LiteGraph.createNode("FiLShowAny") as Node;
      const director = window.LiteGraph.createNode("FiLPromptDirector") as Node;
      provider.pos = [-250, 120];
      passthrough.pos = [-650, 120];
      director.pos = [120, 120];
      window.app.graph.add(provider);
      window.app.graph.add(passthrough);
      window.app.graph.add(director);
      window.app.canvas?.centerOnNode?.(director);
      provider.connect(0, passthrough, passthrough.inputs.findIndex((input) => input.name === "source"));
      passthrough.connect(0, director, director.inputs.findIndex((input) => input.name === "config"));
    });
    const panel = page.locator(".fil-pd-root");
    const instruction = panel.locator('[data-fil-field="instruction"] textarea');
    await instruction.fill(original);
    await panel.getByTitle(/Instruction Editing Settings/).click();
    const settings = page.getByRole("dialog", { name: "Instruction Editing Settings" });
    await expect(settings.getByRole("slider")).toBeHidden();
    await settings.getByText("Advanced", { exact: true }).click();
    const temperature = settings.getByRole("slider", { name: "Temperature" });
    const previewAll = settings.getByRole("switch", { name: "Preview all edits" });
    await expect(previewAll).toHaveAttribute("aria-checked", "false");
    await temperature.fill("0.2");
    await settings.getByRole("button", { name: "Comprehensive" }).click();
    await settings.locator(".fil-asm-footer").getByRole("button", { name: "Done", exact: true }).click();
    const saved = await page.evaluate(() => window.app.graph.serialize?.());
    await page.evaluate((graph) => window.app.loadGraphData?.(graph), saved);
    await panel.getByTitle(/Instruction Editing Settings/).click();
    await expect(settings.getByRole("button", { name: "Comprehensive" })).toHaveAttribute("aria-pressed", "true");
    await settings.getByText("Advanced", { exact: true }).click();
    await expect(temperature).toHaveValue("0.2");
    await settings.locator(".fil-asm-footer").getByRole("button", { name: "Done", exact: true }).click();
    await page.evaluate(() => {
      const provider = window.app.graph._nodes[0] as { widgets: { name: string; value: unknown }[] };
      provider.widgets.find((widget) => widget.name === "model")!.value = "qwen2.5:7b";
    });
    const expand = panel.getByTitle(/^Expand/);
    const preview = page.getByRole("dialog", { name: "Review instruction" });
    await expand.click();
    await expect(preview.getByText(original, { exact: true })).toBeVisible();
    await expect(preview.getByText(proposal, { exact: true })).toBeVisible();
    await expect(instruction).toHaveValue(original);
    await preview.getByRole("button", { name: "Keep current text" }).click();
    await expect(instruction).toHaveValue(original);
    await expand.click();
    await preview.getByRole("button", { name: "Apply rewrite" }).click();
    await expect(instruction).toHaveValue(proposal);
    await panel.getByTitle(/^Undo/).click();
    await expect(instruction).toHaveValue(original);
    await panel.getByTitle(/^Rephrase/).click();
    await expect(instruction).toHaveValue(proposal);
    await expect(preview).toBeHidden();
    await panel.getByTitle(/^Undo/).click();
    await panel.getByTitle(/Instruction Editing Settings/).click();
    if (!(await previewAll.isVisible())) await settings.getByText("Advanced", { exact: true }).click();
    await previewAll.click();
    await expect(previewAll).toHaveAttribute("aria-checked", "true");
    await settings.locator(".fil-asm-footer").getByRole("button", { name: "Done", exact: true }).click();
    const withPreview = await page.evaluate(() => window.app.graph.serialize?.());
    await page.evaluate((graph) => window.app.loadGraphData?.(graph), withPreview);
    for (const action of [/^Rephrase/, /^Densify/]) {
      await panel.getByTitle(action).click();
      await expect(preview.getByText(proposal, { exact: true })).toBeVisible();
      await expect(instruction).toHaveValue(original);
      await preview.getByRole("button", { name: "Keep current text" }).click();
    }
    expect(requests.map(({ operation }) => operation)).toEqual(["expand", "expand", "rephrase", "rephrase", "densify"]);
    expect(requests[0]).toMatchObject({ operation: "expand", length: "comprehensive", temperature: 0.2, text: original });
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Prompt Director restores all six execution widget connections", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const result = await page.evaluate(async () => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ value: unknown }>;
        connect(slot: number, target: Node, input: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node;
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const target = make("FiLPromptDirector", [120, 80]);
      const values = {
        mode: "Video (Wan2.1 / Hunyuan / LTX)", camera_motion: "Dolly In / Push-in", language: "ru",
        instruction: "Keep the scene.", source_prompt: 'Two cups, no steam. A card reads "CAFÉ".', seed: 741,
      };
      for (const [index, [name, value]] of Object.entries(values).entries()) {
        const slot = target.inputs.findIndex(input => input.name === name);
        if (slot < 0) throw new Error(`Missing socket ${name}`);
        const source = make("PrimitiveNode", [-280, 60 + index * 80]);
        source.connect(0, target, slot);
        if (target.inputs[slot].link == null) throw new Error(`Connection refused: ${name}`);
        source.widgets[0].value = value;
      }
      const graph = JSON.parse(JSON.stringify(window.app.graph.serialize?.()));
      await window.app.loadGraphData?.(graph);
      const app = window.app as unknown as {
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      return { inputs: (await app.graphToPrompt()).output[String(target.id)].inputs, values };
    });
    expect(result.inputs).toMatchObject(result.values);
    expect(result.inputs).not.toHaveProperty("control_after_generate");
    const panel = page.locator(".fil-pd-root");
    await openSettings(panel);
    await expect(panel.locator('[data-fil-field="instruction"] textarea')).toHaveAttribute("readonly", "");
    await expect(panel.locator('[data-fil-field="source_prompt"] textarea')).toHaveAttribute("readonly", "");
    await expect(panel.getByRole("textbox", { name: /Seed/ })).toBeDisabled();
    await expect(panel.locator('select[aria-label*="Camera"]:disabled')).toHaveCount(1);
    await expect(panel.getByRole("group", { name: /Mode/ }).locator("button:disabled")).toHaveCount(2);
    await expect(panel.getByRole("group", { name: /Language/ }).locator("button:disabled")).toHaveCount(3);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Prompt Director snapshots defaults and reopens legacy nodes with factory settings", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const result = await page.evaluate(async () => {
      const key = "fil_assist_default_settings_instruction";
      const property = "fil_assist_instruction_settings";
      type Node = { properties: Record<string, { creativity: number }> };
      const setDefaults = (creativity: number) => localStorage.setItem(key, JSON.stringify({ creativity }));
      function create() {
        const node = window.LiteGraph.createNode("FiLPromptDirector") as Node;
        window.app.graph.add(node);
        return node;
      }
      localStorage.removeItem(key);
      create();
      const saved = JSON.parse(JSON.stringify(window.app.graph.serialize?.()));
      const snapshot = saved.nodes[0].properties[property]?.creativity;
      setDefaults(0.2);
      await window.app.loadGraphData?.(saved);
      const reopened = (window.app.graph._nodes[0] as Node).properties[property]?.creativity;
      const fresh = create().properties[property]?.creativity;
      delete saved.nodes[0].properties[property];
      await window.app.loadGraphData?.(saved);
      const legacy = (window.app.graph._nodes[0] as Node).properties[property]?.creativity;
      return { snapshot, reopened, fresh, legacy };
    });
    expect(result).toEqual({ snapshot: 0.7, reopened: 0.7, fresh: 0.2, legacy: 0.7 });
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Prompt Director restores its settings and both graph links", async ({ page }) => {
  await page.route("**/fil_design_imagemind/models/**", (route) =>
    route.fulfill({ json: { models: [], status: "offline" } }));
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string }>;
        connect(output: number, to: Node, input: number): unknown;
      };
      const make = (type: string, x: number) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = [x, 80];
        window.app.graph.add(node);
        return node;
      };
      const provider = make("FiLProviderLoader", 30);
      const director = make("FiLPromptDirector", 380);
      const output = make("FiLShowAny", 800);
      provider.connect(0, director, director.inputs.findIndex((input) => input.name === "config"));
      director.connect(0, output, output.inputs.findIndex((input) => input.name === "source"));
      return { provider: provider.id, director: director.id, output: output.id };
    });
    const panel = page.locator(".fil-pd-root");
    const instruction = panel.locator("textarea").nth(0);
    const source = panel.locator("textarea").nth(1);
    const seed = panel.getByRole("textbox", { name: /Seed/ });
    await openSettings(panel);
    const mode = panel.getByRole("group", { name: /Mode/ });
    const video = mode.getByRole("button", { name: /Video/ });
    const image = mode.getByRole("button", { name: /DiT Image/ });
    const russian = panel.getByRole("button", { name: /Russian|Русский/ });
    const camera = panel.locator('select[aria-label*="Camera"]');
    await expect(camera).toBeHidden();
    await expect.poll(() => panel.locator(".fil-w-segmented button").evaluateAll((buttons) =>
      buttons.filter((button) => button.scrollWidth > button.clientWidth).map((button) => button.textContent?.trim()),
    )).toEqual([]);
    const imageHeight = (await panel.boundingBox())!.height;
    for (let i = 0; i < 3; i++) {
      await video.click();
      await expect(camera).toBeVisible();
      await expect.poll(async () => (await panel.boundingBox())!.height).toBeLessThan(imageHeight + 110);
      await image.click();
      await expect(camera).toBeHidden();
      await expect.poll(async () => Math.abs((await panel.boundingBox())!.height - imageHeight)).toBeLessThan(6);
    }
    await instruction.fill("Restyle as watercolor.");
    await source.fill('Two red cups. A card reads "#42 / CAFÉ – 東京". No steam.');
    await seed.fill("741");
    await seed.press("Enter");
    await seed.fill("9007199254740993");
    await seed.press("Enter");
    await expect(seed).toHaveValue("741");
    await expect(page.getByText(/The previous value was kept\./).first()).toBeVisible();
    await russian.click();
    await video.click();
    await camera.selectOption("Dolly In / Push-in");
    const saved = await page.evaluate(() => window.app.graph.serialize?.());
    await page.evaluate((graph) => window.app.loadGraphData?.(graph), saved);
    await openSettings(panel);
    await expect(instruction).toHaveValue("Restyle as watercolor.");
    await expect(source).toHaveValue('Two red cups. A card reads "#42 / CAFÉ – 東京". No steam.');
    await expect(seed).toHaveValue("741");
    await expect(russian).toHaveAttribute("aria-pressed", "true");
    await expect(video).toHaveAttribute("aria-pressed", "true");
    await expect(camera).toHaveValue("Dolly In / Push-in");
    const output = await page.evaluate(async () => {
      const app = window.app as unknown as {
        graphToPrompt(): Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      return (await app.graphToPrompt()).output;
    });
    expect(output[String(ids.director)].inputs).toMatchObject({
      config: [String(ids.provider), 0],
      instruction: "Restyle as watercolor.",
      source_prompt: 'Two red cups. A card reads "#42 / CAFÉ – 東京". No steam.',
      mode: "Video (Wan2.1 / Hunyuan / LTX)",
      camera_motion: "Dolly In / Push-in",
      language: "ru",
      seed: 741,
    });
    expect(output[String(ids.output)].inputs.source).toEqual([String(ids.director), 0]);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Prompt Director keeps its text sockets beside the fields through a drag and reload", async ({ page }, testInfo) => {
  const vue = testInfo.project.name === "nodes2";
  await page.setViewportSize({ width: 1480, height: 1100 });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const sourceId = await page.evaluate(() => {
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as { id: number; pos: [number, number] };
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const director = make("FiLPromptDirector", [150, 100]);
      window.app.canvas?.centerOnNode?.(director);
      return make("PrimitiveString", [-160, 215]).id;
    });
    const panel = page.locator(".fil-pd-root");
    await expect(panel).toBeVisible();

    const positions = () => page.evaluate(({ vue, sourceId }) => {
      type Node = {
        inputs: { name: string }[];
        getInputPos(index: number): [number, number];
        getOutputPos(index: number): [number, number];
      };
      const [director, source] = window.app.graph._nodes as Node[];
      const canvas = window.app.canvas!;
      const bounds = canvas.canvas!.getBoundingClientRect();
      const center = (element: Element | null): [number, number] => {
        const rect = element?.getBoundingClientRect();
        return rect?.height ? [rect.x + rect.width / 2, rect.y + rect.height / 2] : [NaN, NaN];
      };
      const screen = ([x, y]: [number, number]): [number, number] => [
        bounds.left + (x + (canvas.ds?.offset?.[0] ?? 0)) * (canvas.ds?.scale ?? 1),
        bounds.top + (y + (canvas.ds?.offset?.[1] ?? 0)) * (canvas.ds?.scale ?? 1),
      ];
      const input = (name: string) => vue
        ? center(document.querySelector(`[data-widget-name="${name}"] [data-testid="slot-dot"]`))
        : screen(director.getInputPos(director.inputs.findIndex((slot) => slot.name === name)));
      const align = (name: string) => Math.abs(input(name)[1] - center(document.querySelector(`.fil-pd-root [data-fil-field="${name}"]`))[1]);
      return {
        from: vue ? center(document.querySelector(`[data-slot-key="${sourceId}-out-0"]`)) : screen(source.getOutputPos(0)),
        to: input("source_prompt"),
        error: Math.max(align("instruction"), align("source_prompt")),
      };
    }, { vue, sourceId });
    await expect.poll(async () => (await positions()).error).toBeLessThan(8);
    const { from, to } = await positions();
    await page.mouse.move(...from);
    await page.mouse.down();
    await page.mouse.move(...to, { steps: 15 });
    await page.mouse.up();

    const field = panel.locator('[data-fil-field="source_prompt"] textarea');
    await expect(field).toHaveAttribute("readonly", "");
    await expect.poll(async () => (await positions()).error).toBeLessThan(8);
    const expandedHeight = (await panel.boundingBox())!.height;
    const toggle = () => page.evaluate(() => {
      const [director] = window.app.graph._nodes as { collapse(): void }[];
      director.collapse();
    });
    for (let i = 0; i < 3; i++) {
      await toggle();
      await expect(panel).toBeHidden();
      await toggle();
      await expect(panel).toBeVisible();
      await expect.poll(async () => Math.abs((await panel.boundingBox())!.height - expandedHeight)).toBeLessThan(6);
      await expect.poll(async () => (await positions()).error).toBeLessThan(8);
    }
    const saved = await page.evaluate(() => window.app.graph.serialize?.());
    await page.evaluate((graph) => window.app.loadGraphData?.(graph), saved);
    await expect(field).toHaveAttribute("readonly", "");
    await expect.poll(async () => (await positions()).error).toBeLessThan(8);
  } finally {
    await closeScratchWorkflow(page);
  }
});
