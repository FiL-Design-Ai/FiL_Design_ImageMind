import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Scene Map distinguishes ineffective choices and promotes only existing textures", async ({ page }, testInfo) => {
  const templates = page.getByRole("dialog").filter({ has: page.getByTestId("template-workflows-content") });
  await page.addLocatorHandler(templates, (dialog) => dialog.getByRole("button", { name: "Close dialog" }).click());
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": testInfo.project.name === "nodes2" } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const scene = { schema_version: 1, framing: "tight portrait", subject: "a person", details: [
      { id: "hair", observed: "Blue fringe." }, { id: "cheek", observed: "Pink cheek." },
    ] };
    await page.evaluate(map => {
      const node = window.LiteGraph.createNode("FiLOpticScanner") as {
        _filScannerSeedState: { nodeState: Record<string, unknown> };
      };
      window.app.graph.add(node);
      Object.assign(node._filScannerSeedState.nodeState, {
        agent: "🌆 City", agent_focus: "🔍 Perfect Imperfections", language: "en",
        model_type: "MiniMax H3 Image", scene_map: map, scene_map_enabled: true,
      });
      window.app.canvas?.centerOnNode?.(node);
    }, JSON.stringify({ scene }));
    const editor = page.locator(".scene-map-editor");
    const notice = page.locator(".map-effect");
    await expect(notice).toHaveCount(2);
    await expect(notice.first()).toContainText("City");
    await expect(notice.last()).toContainText("Perfect Imperfections");
    await expect(editor).toHaveJSProperty("open", false);
    await editor.locator(":scope > summary").click();
    await editor.getByText("cheek", { exact: true }).click();
    const field = editor.locator('[data-map-field="details.cheek.observed"]');
    await field.fill("Fine pores on the cheek.");
    await field.press("Tab");
    await editor.locator(":scope > summary").click();
    await expect(notice).toHaveCount(1);
    await expect(notice).toContainText("City");
    const textures = page.locator(".map-textures");
    await expect(textures).toHaveJSProperty("open", false);
    await textures.locator("summary").click();
    await expect(textures.locator("li")).toHaveText("Fine pores on the cheek");
    await expect(editor).toHaveJSProperty("open", false);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Scene Map jumps to active conflicting fields and clears after editing", async ({ page }, testInfo) => {
  const vue = testInfo.project.name === "nodes2";
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": vue } });
  });
  const map = {
    scene: {
      schema_version: 3, width: 600, height: 800, subject: "a woman", composition: "Hands near the chin.",
      source_medium: null, medium_evidence: null, crop: null, lighting: null, pose: null, overlaps: [],
      elements: [{ id: "hands", kind: "gesture", appearance: "Two bare hands overlap.", material: null }],
    },
    photographic_treatments: { composition: {
      observation: "Hands near the chin.", basis: "Shape",
      rendering: "Two hands covered in black and gray mechanical components.",
    } },
  };
  const entry = { scene_map: JSON.stringify(map), scene_fragments: [], scene_agent: "Raw Realism", scene_focus: "None" };
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    await page.evaluate(entry => {
      const node = window.LiteGraph.createNode("FiLOpticScanner") as {
        pos: [number, number]; _filScannerSeedState: { nodeState: Record<string, unknown> };
        onExecuted: (entry: Record<string, unknown>) => void;
      };
      node.pos = [160, 100];
      window.app.graph.add(node);
      Object.assign(node._filScannerSeedState.nodeState, {
        agent: "📸 Raw Realism", agent_focus: "None", model_type: "MiniMax H3 Image", scene_map: "", scene_map_enabled: true,
      });
      node.onExecuted({ fil_scanner: [{ ...entry, scene_request: "" }] });
      window.app.canvas?.centerOnNode?.(node);
    }, entry);
    const editor = page.locator(".scene-map-editor");
    const issue = page.locator(".map-issue");
    await expect(issue).toHaveCount(1);
    await expect(editor.locator("textarea.map-warn")).toHaveCount(2);
    await expect(editor).toHaveJSProperty("open", false);
    await expect(editor.locator("textarea").first()).toBeHidden();
    const compact = (await editor.boundingBox())!.height;
    await issue.getByRole("button", { name: /bare hands/i }).click();
    await expect(editor).toHaveJSProperty("open", true);
    await expect(editor.locator('[data-map-field="elements.hands.appearance"]')).toBeFocused();
    await issue.getByRole("button", { name: /mechanical components/i }).click();
    const target = editor.locator('[data-map-field="photo:composition"]');
    await expect(target).toBeFocused();
    await expect(target).toBeInViewport({ ratio: 0.95 });
    expect(await target.evaluate(el => {
      const input = el as HTMLTextAreaElement;
      return input.value.slice(input.selectionStart, input.selectionEnd);
    })).toBe("hands covered in black and gray mechanical components");
    const original = await target.inputValue();
    const oldText = "hands covered in black and gray mechanical components";
    const newText = original.replace(oldText, "two overlapping bare hands");
    await target.fill(newText);
    await target.press("Tab");
    await expect(page.locator(".map-clear")).toContainText("No obvious conflicts");
    await expect(editor.locator("textarea.map-warn")).toHaveCount(0);
    const edited = await page.evaluate(() => {
      const node = window.app.graph._nodes[0] as { _filScannerSeedState: { nodeState: Record<string, string> } };
      return JSON.parse(node._filScannerSeedState.nodeState.scene_map!);
    });
    const expected = JSON.parse(entry.scene_map);
    expected.photographic_treatments.composition.rendering = newText;
    expect(edited).toEqual(expected);
    await editor.locator(":scope > summary").click();
    await expect(editor).toHaveJSProperty("open", false);
    await expect.poll(async () => (await editor.boundingBox())!.height).toBeCloseTo(compact, 0);
  } finally {
    await closeScratchWorkflow(page);
  }
});

const initial = JSON.stringify({
  scene: {
    schema_version: 1, framing: "tight vertical", subject: "a person with blue bangs",
    details: [{ id: "finger_bands", observed: "Dark blue bands cross the fingers.", surface: null }],
    lighting: "Cool light falls across the hands.",
  },
});

test("Scene Map edits survive a saved workflow and late vision does not overwrite them", async ({ page }, testInfo) => {
  const vue = testInfo.project.name === "nodes2";
  await page.setViewportSize({ width: 1420, height: 1100 });
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": vue } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const id = await page.evaluate(() => {
      const node = window.LiteGraph.createNode("FiLOpticScanner") as {
        id: number; pos: [number, number];
        _filScannerSeedState: { nodeState: Record<string, unknown> };
      };
      node.pos = [160, 100];
      window.app.graph.add(node);
      Object.assign(node._filScannerSeedState.nodeState, {
        agent: "Raw Realism", model_type: "Krea 2",
        agent_focus: "None", language: "en", detail_level: "normal", response_format: "text", scene_map: "",
      });
      window.app.canvas?.centerOnNode?.(node);
      return node.id;
    });
    const editor = page.locator(".scene-map");
    const toggle = page.getByRole("switch", { name: /Scene Map|Карта кадра/ });
    await expect(editor).toHaveCount(0);
    await toggle.click();
    await expect(editor).toBeVisible();
    await expect(editor.getByRole("status")).toHaveText(/Run Queue to read the image|Запусти Queue, чтобы считать кадр/);
    await expect(editor.locator("button, summary, textarea")).toHaveCount(0);
    const header = await toggle.locator("..").boundingBox();
    const panel = await editor.boundingBox();
    if (header && panel) {
      await testInfo.attach("scene-map-empty", { contentType: "image/png", body: await page.screenshot({
        clip: { x: panel.x, y: header.y, width: panel.width, height: panel.y + panel.height - header.y + 2 },
      }) });
    }
    await page.evaluate(({ id, initial }) => {
      const node = window.app.graph._nodes.find(node => (node as { id: number }).id === id) as {
        onExecuted: (entry: Record<string, unknown>) => void;
        _filScannerSeedState: { nodeState: Record<string, unknown> };
      };
      node.onExecuted({ fil_scanner: [{ scene_request: node._filScannerSeedState.nodeState.scene_map ?? "", scene_map: initial, scene_fragments: [] }] });
    }, { id, initial });
    const fields = editor.locator(".scene-map-editor");
    await expect(fields).toHaveJSProperty("open", false);
    await fields.locator(":scope > summary").click();
    await editor.getByText("finger_bands", { exact: true }).click();
    await editor.getByRole("button", { name: /Read again|Считать заново/ }).click();
    const request = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find(node => (node as { id: number }).id === id) as {
        _filScannerSeedState: { nodeState: Record<string, unknown> };
      };
      return String(node._filScannerSeedState.nodeState.scene_map);
    }, id);
    expect(request).toMatch(/^read:/);
    const field = editor.getByLabel(/Surface|Поверхность/);
    const value = "The dark color follows continuous skin.";
    await field.fill(value);
    await field.blur();
    const restored = await page.evaluate(async ({ id, old, request }) => {
      const app = window.app as typeof window.app & {
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find(node => (node as { id: number }).id === id) as {
        onExecuted: (entry: Record<string, unknown>) => void;
      };
      node.onExecuted({ fil_scanner: [{ scene_request: request, scene_map: old, scene_fragments: [] }] });
      const workflow = app.graph.serialize?.();
      await app.loadGraphData?.(workflow);
      const prompt = (await app.graphToPrompt()).output[String(id)]?.inputs;
      return { map: JSON.parse(String(prompt?.scene_map)), enabled: prompt?.scene_map_enabled, model: prompt?.model_type };
    }, { id, old: initial, request });
    expect(restored.enabled).toBe(true);
    expect(restored.model).toBe("Krea 2");
    expect(restored.map.scene.details[0]).toEqual({
      id: "finger_bands", observed: "Dark blue bands cross the fingers.", surface: value,
    });
    await expect(fields).toHaveJSProperty("open", false);
    await toggle.click();
    await expect(editor).toHaveCount(0);
    await toggle.click();
    await expect(fields).toHaveJSProperty("open", false);
    await fields.locator(":scope > summary").click();
    await expect(editor.getByText("finger_bands", { exact: true })).toBeVisible();
  } finally {
    await closeScratchWorkflow(page);
  }
});


for (const count of [20, 22, 23]) {
  test(`A positional Scanner workflow retains its settings and connections (${count} widgets)`, async ({ page }, testInfo) => {
    const vue = testInfo.project.name === "nodes2";
    const previous = JSON.parse(readFileSync(
      new URL("../../../example_workflows/fil-image-to-prompt.json", import.meta.url), "utf8",
    ));
    const node = previous.nodes.find((entry: { type: string }) => entry.type === "FiLOpticScanner");
    delete node.fil_state;
    // Keep the trailing DOM state both before and after adding Scene Map and Creative freedom.
    node.widgets_values.splice(count, 23 - count);
    if (count === 23) node.widgets_values[22] = "Develop";
    else {
      delete node.widgets_values[count].nodeState.creative_freedom;
      delete node.widgets_values[count].initialValues.creative_freedom;
    }
    node.widgets_values[16] = "tags";
    node.widgets_values[17] = "Positional workflow prompt";
    node.widgets_values[18] = "Positional negative";
    node.widgets_values[19] = "Positional custom style";
    await page.route("**/settings", async route => {
      if (route.request().method() !== "GET") return route.fulfill({ json: {} });
      const response = await route.fetch();
      return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": vue } });
    });
    await page.goto("/");
    await openBlankWorkflow(page);
    try {
      const inputs = await page.evaluate(async ({ previous, id }) => {
        const app = window.app as typeof window.app & {
          graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
        };
        await app.loadGraphData?.(previous);
        return (await app.graphToPrompt()).output[String(id)]?.inputs;
      }, { previous, id: node.id });
      expect(inputs).toMatchObject({
        language: "en", prompt: "Positional workflow prompt", prompt_mode: "Auto", response_format: "tags",
        negative_prompt: "Positional negative", custom_style: "Positional custom style",
        image: ["1", 0], config: ["2", 0],
      });
      expect(inputs?.scene_map ?? "").toBe("");
      expect(inputs?.scene_map_enabled ?? false).toBe(false);
      expect(inputs?.creative_freedom).toBe(count === 23 ? "Develop" : "Auto");
    } finally {
      await closeScratchWorkflow(page);
    }
  });
}
