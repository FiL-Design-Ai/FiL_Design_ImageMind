import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test.describe("Latent Upscaler Pro on a real ComfyUI canvas", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  for (const [mode, vue] of [["Classic", false], ["Nodes 2.0", true]] as const) {
    test(`${mode} edits Scale By without a duplicate caption`, async ({ page }) => {
      await page.route("**/settings", async route => {
        if (route.request().method() !== "GET") return route.fulfill({ json: {} });
        const response = await route.fetch();
        await route.fulfill({ response, json: {
          ...await response.json(), "Comfy.VueNodes.Enabled": vue,
          "Comfy.Templates.HasOpenedLibrary": true, "FiL_Design_ImageMind.Language": "English",
        } });
      });
      await page.goto("/");
      await openBlankWorkflow(page);
      await page.evaluate(() => {
        const node = window.LiteGraph.createNode("FiLLatentUpscalePro") as { pos: number[] };
        node.pos = [245, 160];
        window.app.graph.add(node);
        window.app.canvas?.setDirty?.(true, true);
      });
      await page.waitForFunction(expected => Boolean((window.LiteGraph as { vueNodesMode?: boolean }).vueNodesMode) === expected, vue);
      const panel = page.locator(".fil-latent-scale-root");
      const slider = panel.getByRole("slider", { name: /scale by/i });
      await slider.press("Enter");
      const editor = panel.getByRole("textbox", { name: /scale by/i });
      await expect(editor).toBeFocused();
      const caption = panel.locator(".fil-ui-preview-caption");
      await expect(caption).toHaveText(/scale by/i);
      await expect(caption).toBeVisible();
      const captionBox = await caption.boundingBox();
      const editorBox = await editor.boundingBox();
      expect(captionBox!.x + captionBox!.width).toBeLessThanOrEqual(editorBox!.x);
      await expect(panel.locator(".fil-w-num-inline-label")).toBeHidden();
      await editor.fill("1,25");
      await editor.press("Enter");
      await expect(slider).toHaveAttribute("aria-valuetext", "1.25");
      await slider.press("Enter");
      await editor.fill("2.50");
      await editor.press("Escape");
      await expect(slider).toHaveAttribute("aria-valuetext", "1.25");
    });
  }

  test("accepts connections for every widget and exposes all sizes when Mode is linked", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);
    const result = await page.evaluate(async () => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ value: unknown }>;
        connect(slot: number, target: Node, input: number): unknown;
      };
      const make = (kind: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(kind) as Node;
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const scaler = make("FiLLatentUpscalePro", [220, 100]);
      const values = {
        mode: "Target Size", scale_by: 2, target_width: 256, target_height: 192, longest_edge: 512,
        upscale_method: "bicubic", snap_to: "16 px (DiT Patch 2x2)", round_mode: "up",
      };
      for (const [index, [key, value]] of Object.entries(values).entries()) {
        const slot = scaler.inputs.findIndex(input => input.name === key);
        if (slot < 0) throw new Error(`Missing input: ${key}`);
        const source = make("PrimitiveNode", [-220, 60 + index * 85]);
        source.connect(0, scaler, slot);
        if (scaler.inputs[slot].link == null) throw new Error(`Connection refused: ${key}`);
        source.widgets[0].value = value;
      }
      const app = window.app as unknown as {
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const graph = JSON.parse(JSON.stringify(window.app.graph.serialize?.()));
      await window.app.loadGraphData?.(graph);
      return { inputs: (await app.graphToPrompt()).output[String(scaler.id)].inputs, values };
    });
    expect(result.inputs).toMatchObject(result.values);
    const panel = page.locator(".fil-latent-scale-root");
    await expect(panel.locator("select:disabled")).toHaveCount(4);
    await expect(panel.locator("label").filter({ hasText: /longest edge/i })).toBeVisible();
    await expect(panel.getByRole("slider", { name: /scale by/i })).toBeVisible();
  });

  test("keeps target-size settings through workflow save and queues them unchanged", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);

    await page.evaluate(async () => {
      const node = window.LiteGraph.createNode("FiLLatentUpscalePro") as { pos: [number, number] } | null;
      if (!node) throw new Error("FiLLatentUpscalePro did not instantiate");
      node.pos = [80, 80];
      window.app.graph.add(node);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(node);
      window.app.canvas?.setDirty?.(true, true);
    });

    const panel = page.locator(".fil-latent-scale-root");
    await expect(panel).toBeVisible();
    const selects = panel.locator("select");
    await selects.nth(0).selectOption("Target Size");
    await panel.locator('input[type="text"]').nth(0).fill("256");
    await panel.locator('input[type="text"]').nth(0).press("Enter");
    await panel.locator('input[type="text"]').nth(1).fill("192");
    await panel.locator('input[type="text"]').nth(1).press("Enter");
    await selects.nth(1).selectOption("bicubic");
    await selects.nth(2).selectOption("16 px (DiT Patch 2x2)");
    await selects.nth(3).selectOption("up");

    const stateBefore = await page.evaluate(() => {
      const node = (window.app.graph._nodes as Array<{
        comfyClass?: string;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLLatentUpscalePro");
      const state = node?._filVueApps?.fil_latent_upscale_pro_view?.state.nodeState;
      if (!state) throw new Error("Latent Upscaler Pro panel did not mount");
      return JSON.parse(JSON.stringify(state)) as Record<string, unknown>;
    });

    const saved = await page.evaluate(() => JSON.parse(JSON.stringify(window.app.graph.serialize?.())));
    await page.evaluate(async (data) => {
      if (!window.app.loadGraphData) throw new Error("ComfyUI loadGraphData is unavailable");
      await window.app.loadGraphData(data);
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
    }, saved);

    const after = await page.evaluate(async () => {
      const node = (window.app.graph._nodes as Array<{
        id: number;
        comfyClass?: string;
        _filVueApps?: Record<string, { state: { nodeState: Record<string, unknown> } }>;
      }>).find((item) => item.comfyClass === "FiLLatentUpscalePro");
      const state = node?._filVueApps?.fil_latent_upscale_pro_view?.state.nodeState;
      if (!node || !state) throw new Error("Latent Upscaler Pro did not remount after workflow load");
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let output: Record<string, { inputs?: Record<string, unknown> }> | undefined;
      app.api.queuePrompt = (...args) => {
        output = (args[1] as { output: Record<string, { inputs?: Record<string, unknown> }> }).output;
        return { prompt_id: "latent-upscale-pro-workflow-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return {
        state: JSON.parse(JSON.stringify(state)) as Record<string, unknown>,
        inputs: output?.[String(node.id)]?.inputs,
      };
    });

    const expected = {
      mode: "Target Size",
      target_width: 256,
      target_height: 192,
      upscale_method: "bicubic",
      snap_to: "16 px (DiT Patch 2x2)",
      round_mode: "up",
    };
    expect(stateBefore).toMatchObject(expected);
    expect(after.state).toMatchObject(expected);
    expect(after.inputs).toMatchObject(expected);
  });
});
