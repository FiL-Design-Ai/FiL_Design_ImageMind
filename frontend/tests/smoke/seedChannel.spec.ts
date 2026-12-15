import { resolve } from "node:path";
import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test("SEED locks native and FiL fields, reaches only seed, and unlocks after disconnect", async ({ page }, testInfo) => {
  // Verify the worktree bundle against the running host without replacing its installed files.
  if (process.env.FIL_SMOKE_DIST) {
    await page.route("**/extensions/FiL_Design_ImageMind/fil_design_imagemind.js*", (route) =>
      route.fulfill({ path: resolve(process.env.FIL_SMOKE_DIST!, "fil_design_imagemind.js"), contentType: "text/javascript" }));
  }
  await page.goto("/");
  await openBlankWorkflow(page);
  // The test toggles the wireless switch mid-run; a failure must not leave it changed.
  const wirelessWas = await page.evaluate(async () => {
    const setting = (window.app as unknown as { extensionManager: { setting: { get(id: string): unknown; set(id: string, value: boolean): Promise<void> } } }).extensionManager.setting;
    const was = setting.get("FiL_Design_ImageMind.Wireless.Enabled");
    await setting.set("FiL_Design_ImageMind.Wireless.Enabled", true);
    return was;
  });
  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number; pos: number[];
        inputs: Array<{ name: string; link?: number | null }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: number[]) => {
        const n = window.LiteGraph.createNode(type) as Node;
        if (!n) throw new Error(`${type} is unavailable`);
        n.pos = pos;
        window.app.graph.add(n);
        return n;
      };
      const source = make("FiLSeed", [40, 40]);
      const channel = make("FiLChannel", [400, 40]);
      const samplerType = window.LiteGraph.registered_node_types.FiLTwoStageSamplerV2 ? "FiLTwoStageSamplerV2" : "KreaTwoStageSampler";
      const native = make(samplerType, [720, 40]);
      const fil = make("FiLKSampler", [1120, 40]);
      source.connect(0, channel, channel.inputs.findIndex(slot => slot.name === "value.value0"));
      return { source: source.id, channel: channel.id, native: native.id, fil: fil.id };
    });
    const locks = () => page.evaluate((ids) => {
      return [ids.native, ids.fil].map((id) => {
        const n = window.app.graph._nodes.find((n) => (n as { id: number }).id === id) as {
          widgets: Array<{ name: string; disabled?: boolean }>;
          _filVueApps?: Record<string, { host: HTMLElement }>;
        };
        return {
          disabled: n.widgets.filter((w) => w.disabled).map((w) => w.name),
          panelSeedDisabled: Object.values(n._filVueApps ?? {})[0]?.host.querySelector<HTMLInputElement>('.fil-w-numfield input')?.disabled,
        };
      });
    }, ids);
    await expect.poll(async () => (await locks())[0].disabled).toEqual(["seed", "control_after_generate"]);
    await expect.poll(async () => (await locks())[1].disabled.includes("seed")).toBe(true);
    await expect.poll(async () => (await locks())[1].panelSeedDisabled).toBe(true);
    await page.evaluate(() => {
      const canvas = window.app.canvas;
      if (canvas?.ds) { canvas.ds.scale = 0.7; canvas.ds.offset = [30, 230]; }
      canvas?.setDirty?.(true, true);
    });
    await page.screenshot({ path: testInfo.outputPath("seed-channel-locked.png") });
    const prompt = await page.evaluate(async (ids) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let captured: unknown;
      app.api.queuePrompt = (...args) => {
        captured = args[1];
        return { prompt_id: "seed-channel-smoke", number: 0, node_errors: {} };
      };
      try { await app.queuePrompt(0, 1); } catch { /* No GPU work is submitted. */ }
      finally { app.api.queuePrompt = original; }
      const output = (captured as { output: Record<string, { inputs: Record<string, unknown> }> }).output;
      return { native: output[String(ids.native)].inputs, fil: output[String(ids.fil)].inputs };
    }, ids);
    expect(prompt.native.seed).toEqual([String(ids.source), 0]);
    expect(prompt.fil.seed).toEqual([String(ids.source), 0]);
    for (const name of ["stage1_steps", "stage2_steps", "final_width", "final_height"]) {
      expect(typeof prompt.native[name]).toBe("number");
    }
    expect(typeof prompt.fil.steps).toBe("number");
    await page.evaluate(async () => {
      const app = window.app as unknown as { extensionManager: { setting: { set(id: string, value: boolean): Promise<void> } } };
      await app.extensionManager.setting.set("FiL_Design_ImageMind.Wireless.Enabled", false);
    });
    await expect.poll(async () => (await locks()).map((n) => n.disabled)).toEqual([[], []]);
    await expect.poll(async () => (await locks())[1].panelSeedDisabled).toBe(false);
    await page.evaluate(async () => {
      const app = window.app as unknown as { extensionManager: { setting: { set(id: string, value: boolean): Promise<void> } } };
      await app.extensionManager.setting.set("FiL_Design_ImageMind.Wireless.Enabled", true);
    });
    await expect.poll(async () => (await locks())[0].disabled).toContain("seed");
    await page.evaluate((id) => {
      const channel = window.app.graph._nodes.find((n) => (n as { id: number }).id === id) as { inputs: { name: string }[]; disconnectInput(slot: number): void };
      channel.disconnectInput(channel.inputs.findIndex(slot => slot.name === "value.value0"));
    }, ids.channel);
    await expect.poll(async () => (await locks()).map((n) => n.disabled)).toEqual([[], []]);
    await expect.poll(async () => (await locks())[1].panelSeedDisabled).toBe(false);
    await page.screenshot({ path: testInfo.outputPath("seed-channel-unlocked.png") });
  } finally {
    await page.evaluate(async (was) => {
      const setting = (window.app as unknown as { extensionManager: { setting: { set(id: string, value: unknown): Promise<void> } } }).extensionManager.setting;
      await setting.set("FiL_Design_ImageMind.Wireless.Enabled", was);
    }, wirelessWas);
    await closeScratchWorkflow(page);
  }
});
