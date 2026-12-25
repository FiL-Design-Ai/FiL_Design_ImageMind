import { expect, test, type Locator, type Page } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

type Field = {
  key: string;
  selector: string;
  label?: RegExp;
  increment: number;
};

const tileFields: Field[] = [
  { key: "tile_size", selector: ".fil-up-field", label: /Tile size/i, increment: 64 },
  { key: "tile_overlap", selector: ".fil-up-field", label: /Overlap/i, increment: 8 },
  { key: "manual_tile_cols", selector: ".fil-up-field", label: /Cols/i, increment: 1 },
  { key: "manual_tile_rows", selector: ".fil-up-field", label: /Rows/i, increment: 1 },
];

const fieldsByNode: Record<string, Field[]> = {
  FiLHighResFix: [{ key: "iterations", selector: ".fil-iterations-row input.fil-w-num", increment: 1 }],
  FiLKSampler: [{ key: "seed", selector: ".fil-ks-seed input.fil-w-num", increment: 1 }],
  FiLKrea2TiledDiffusion: [{ key: "seed", selector: '.fil-krea2-root input[aria-label*="Seed" i]', increment: 1 }],
  FiLNoiseControl: [{ key: "seed", selector: '.fil-nsc-seed input[aria-label*="Variation seed" i]', increment: 1 }],
  FiLTwoStageSamplerV2: [{ key: "seed", selector: 'input[data-field="seed"]', increment: 1 }],
  FiLUltimateUpscale: [
    { key: "tile_size", selector: 'input.fil-w-num[aria-label="Tile size (px)" i]', increment: 64 },
    { key: "overlap", selector: 'input.fil-w-num[aria-label="Overlap (px)" i]', increment: 8 },
    { key: "seed", selector: 'input.fil-w-num[aria-label="seed" i]', increment: 1 },
    { key: "batch_size", selector: 'input.fil-w-num[aria-label="Tile batch" i]', increment: 1 },
  ],
  FiLUpscaleSimple: tileFields,
  FiLUpscaleTileCalc: tileFields,
  FiLModelResolution: [{ key: "megapixels", selector: '.model-resolution .target input[type="number"]', increment: 0.01 }],
};

async function openNode(page: Page, vue: boolean, type: string): Promise<void> {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    return route.fulfill({ response, json: {
      ...await response.json(),
      "Comfy.VueNodes.Enabled": vue,
      "Comfy.Templates.HasOpenedLibrary": true,
      "FiL_Design_ImageMind.Language": "English",
      "FiL_Design_ImageMind.Theme": "Default",
    } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  await page.waitForFunction(
    expected => Boolean((window.LiteGraph as { vueNodesMode?: boolean }).vueNodesMode) === expected,
    vue,
  );
  await page.evaluate(type => {
    const node = window.LiteGraph.createNode(type) as { pos: number[] } | null;
    if (!node) throw new Error(`Node ${type} is not registered`);
    const canvas = window.app.canvas!;
    const ds = canvas.ds as typeof canvas.ds & { stopAnimation(): void; changeScale(scale: number): void };
    ds.stopAnimation();
    ds.changeScale(1);
    ds.offset![0] = ds.offset![1] = 0;
    node.pos = [245, 140];
    window.app.graph.add(node);
    canvas.setDirty!(true, true);
  }, type);
}

async function savedWidgets(page: Page): Promise<unknown[]> {
  return page.evaluate(() => {
    const graph = window.app.graph.serialize?.() as { nodes: Array<{ widgets_values?: unknown[] }> };
    return JSON.parse(JSON.stringify(graph.nodes[0].widgets_values ?? []));
  });
}

async function queuedInput(page: Page, key: string): Promise<unknown> {
  return page.evaluate(async key => {
    const node = window.app.graph._nodes[0] as { id: string | number };
    const app = window.app as unknown as {
      graphToPrompt(): Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
    };
    return (await app.graphToPrompt()).output[String(node.id)].inputs[key];
  }, key);
}

async function enterDraft(editor: Locator, value: number): Promise<void> {
  await editor.focus();
  await expect(editor).toBeFocused();
  await editor.fill(String(value));
  await expect(editor).toHaveValue(String(value));
}

test.use({ viewport: { width: 1600, height: 1000 } });

for (const [mode, vue] of [["Classic", false], ["Nodes 2.0", true]] as const) {
  test.describe(mode, () => {
    test.afterEach(async ({ page }) => {
      await closeScratchWorkflow(page).catch(() => {});
    });

    for (const [node, fields] of Object.entries(fieldsByNode)) {
      test(`${node} cancels numeric drafts with Escape and commits on Enter or click away`, async ({ page }) => {
        await openNode(page, vue, node);
        for (const field of fields) {
          await test.step(field.key, async () => {
            const root = page.locator(`${field.selector}:visible`);
            const editor = field.label
              ? root.filter({ has: page.locator("label", { hasText: field.label }) }).locator("input.fil-w-num")
              : root;
            await expect(editor).toBeEditable();
            const initial = await editor.inputValue();
            const original = Number(initial);
            expect(Number.isFinite(original)).toBe(true);
            const changed = (steps: number) => Number((original + field.increment * steps).toFixed(2));
            const before = await savedWidgets(page);

            await enterDraft(editor, changed(1));
            await page.keyboard.press("Escape");
            await expect(editor).toHaveValue(initial);
            await expect.poll(() => savedWidgets(page)).toEqual(before);
            await expect.poll(async () => Number(await queuedInput(page, field.key))).toBe(original);

            await enterDraft(editor, changed(2));
            await page.keyboard.press("Enter");
            await expect.poll(async () => Number(await queuedInput(page, field.key))).toBe(changed(2));
            await expect.poll(() => savedWidgets(page)).not.toEqual(before);
            const afterEnter = await savedWidgets(page);

            await enterDraft(editor, changed(3));
            await page.mouse.click(100, 800);
            await expect.poll(async () => Number(await queuedInput(page, field.key))).toBe(changed(3));
            await expect.poll(() => savedWidgets(page)).not.toEqual(afterEnter);
          });
        }
      });
    }

    test("KSampler filters Sampler options and applies the selection", async ({ page }) => {
      await openNode(page, vue, "FiLKSampler");
      const sampler = page.locator('[data-fil-field="sampler_name"] .fil-combo-trigger');
      await sampler.click();
      const options = page.getByRole("listbox").filter({ has: page.getByRole("searchbox") });
      await expect(options.getByRole("option", { name: "euler", exact: true })).toBeVisible();
      await options.getByRole("searchbox").fill("ancestral");
      await expect(options.getByRole("option", { name: "euler", exact: true })).toHaveCount(0);
      await options.getByRole("option", { name: "euler_ancestral", exact: true }).click();
      await expect(sampler).toContainText("euler_ancestral");
      await expect.poll(() => queuedInput(page, "sampler_name")).toBe("euler_ancestral");
    });
  });
}
