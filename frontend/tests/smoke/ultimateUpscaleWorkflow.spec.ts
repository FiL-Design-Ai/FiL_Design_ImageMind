import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow, fillNumber } from "./comfyWindow";

test.describe("Ultimate Upscale on a real ComfyUI canvas", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  test("keeps edited tile settings and image wiring through workflow save", async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 1480, height: 1280 });
    await page.route("**/settings", async route => {
      if (route.request().method() !== "GET") return route.fulfill({ json: {} });
      const response = await route.fetch();
      return route.fulfill({ response, json: {
        ...await response.json(), "Comfy.VueNodes.Enabled": testInfo.project.name === "nodes2",
      } });
    });
    await page.goto("/");
    await openBlankWorkflow(page);

    await page.evaluate(async () => {
      type Node = {
        pos: [number, number];
        inputs: Array<{ name: string }>;
        outputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} did not instantiate`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const image = make("EmptyImage", [40, 80]);
      const mask = make("SolidMask", [40, 380]);
      const upscaler = make("FiLUltimateUpscale", [500, 80]);
      const viewer = make("FiLShowAny", [1000, 80]);
      const imageOut = image.outputs.findIndex((slot) => slot.name === "IMAGE");
      const imageIn = upscaler.inputs.findIndex((slot) => slot.name === "image");
      const maskOut = mask.outputs.findIndex((slot) => slot.name === "MASK");
      const maskIn = upscaler.inputs.findIndex((slot) => slot.name === "refine_mask");
      const outputImage = upscaler.outputs.findIndex((slot) => slot.name === "image");
      const viewerIn = viewer.inputs.findIndex((slot) => slot.name === "source");
      if ([imageOut, imageIn, maskOut, maskIn, outputImage, viewerIn].some((slot) => slot < 0)) {
        throw new Error("Expected IMAGE sockets are missing from the workflow");
      }
      image.connect(imageOut, upscaler, imageIn);
      mask.connect(maskOut, upscaler, maskIn);
      upscaler.connect(outputImage, viewer, viewerIn);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(upscaler);
      window.app.canvas?.setDirty?.(true, true);
    });

    const panel = page.locator(".fil-uup-root");
    await expect(panel).toBeVisible();
    await panel.locator(".fil-uup-chip").filter({ hasText: "3.0x" }).click();
    const selects = panel.locator("select");
    await selects.nth(2).selectOption("fixed");
    await selects.nth(3).selectOption("Chess");
    await selects.nth(4).selectOption("Band Pass");

    const numbers = panel.locator('input[type="text"]');
    const setNumber = async (index: number, value: string) => {
      const input = numbers.nth(index);
      await fillNumber(input, value);
    };
    await setNumber(1, "512");
    await setNumber(2, "128");
    await setNumber(3, "0.5");
    await setNumber(4, "0.4");
    await setNumber(5, "12");
    await setNumber(6, "5.5");
    await setNumber(7, "654321");
    await setNumber(8, "0.3");
    await setNumber(9, "96");
    await setNumber(10, "2");

    const readState = async () => page.evaluate(() => {
      const node = (window.app.graph._nodes as Array<{
        id: number;
        comfyClass?: string;
        inputs?: Array<{ name: string; link?: number | null }>;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLUltimateUpscale");
      const state = node?._filVueApps?.fil_ultimate_upscale_view?.state.nodeState;
      if (!node || !state) throw new Error("Ultimate Upscale panel did not mount");
      return {
        id: node.id,
        state: JSON.parse(JSON.stringify(state)) as Record<string, unknown>,
        maskLinked: node.inputs?.some((input) => input.name === "refine_mask" && input.link != null),
      };
    });
    const before = await readState();

    const saved = await page.evaluate(() => JSON.parse(JSON.stringify(window.app.graph.serialize?.())));
    await page.evaluate(async (data) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(data);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    }, saved);

    await expect(page.locator(".fil-uup-root .fil-uup-chip.active")).toHaveText(["3.0x"]);
    const after = await readState();
    const queuedInputs = await page.evaluate(async (nodeId) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let output: Record<string, { inputs?: Record<string, unknown> }> | undefined;
      app.api.queuePrompt = (...args) => {
        output = (args[1] as { output: Record<string, { inputs?: Record<string, unknown> }> }).output;
        return { prompt_id: "ultimate-upscale-workflow-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return output?.[String(nodeId)]?.inputs;
    }, before.id);

    const expected = {
      scale_by: 3,
      tile_size: 512,
      overlap: 128,
      denoise: 0.5,
      refine_strength: 0.4,
      steps: 12,
      cfg: 5.5,
      seed: 654321,
      traversal_mode: "Chess",
      seam_fix_mode: "Band Pass",
      seam_fix_denoise: 0.3,
      seam_fix_width: 96,
      batch_size: 2,
      control_after_generate: "fixed",
    };
    expect(before.state).toMatchObject(expected);
    expect(after.state).toMatchObject(expected);
    expect(before.maskLinked).toBe(true);
    expect(after.maskLinked).toBe(true);
    expect(queuedInputs?.refine_mask).toEqual([expect.any(String), 0]);
    // ComfyUI treats control_after_generate as a frontend companion widget,
    // so it is persisted on the workflow but omitted from the execution prompt.
    const { control_after_generate: _controlAfterGenerate, ...promptInputs } = expected;
    expect(queuedInputs).toMatchObject(promptInputs);
    expect(queuedInputs).not.toHaveProperty("control_after_generate");
    expect(after.state.seed).toBe(654321);
  });
});
