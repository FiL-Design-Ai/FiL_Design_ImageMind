import { test, expect } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test.skip(!process.env.FIL_REAL_CHANNEL_GPU, "Requires an explicitly selected local Krea2 model and GPU.");

test("📡 Channel feeds a real Krea2 two-stage generation", async ({ page }) => {
  test.setTimeout(600_000);
  await page.goto("/");
  await openBlankWorkflow(page);
  const settings = await page.evaluate(async () => {
    const setting = (window.app as unknown as { extensionManager: { setting: {
      get(id: string): unknown; set(id: string, value: unknown): Promise<void>;
    } } }).extensionManager.setting;
    const enabled = setting.get("FiL_Design_ImageMind.Wireless.Enabled");
    await setting.set("FiL_Design_ImageMind.Wireless.Enabled", true);
    return { enabled };
  });

  try {
    const setup = await page.evaluate(async () => {
      type Widget = { name: string; value: unknown; disabled?: boolean };
      type Slot = { name: string; label?: string; link?: number | null; type: string };
      type Node = {
        id: number; pos: [number, number]; comfyClass: string; title: string;
        inputs: Slot[]; outputs: Slot[]; widgets: Widget[]; properties: Record<string, unknown>;
        connect(output: number, target: Node, input: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node;
        if (!node) throw new Error(`${type} is not registered in this ComfyUI`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const byWidget = (node: Node, name: string, value: unknown) => {
        const widget = node.widgets.find((item) => item.name === name);
        if (!widget) throw new Error(`${node.comfyClass} has no ${name} widget`);
        widget.value = value;
      };
      const bySlot = (node: Node, name: string, side: "inputs" | "outputs") => {
        const index = node[side].findIndex((slot) => slot.name === name);
        if (index < 0) throw new Error(`${node.comfyClass} has no ${name} ${side} slot`);
        return index;
      };
      const wire = (source: Node, output: string, target: Node, input: string) => {
        if (!source.connect(bySlot(source, output, "outputs"), target, bySlot(target, input, "inputs"))) {
          throw new Error(`${source.comfyClass}.${output} did not connect to ${target.comfyClass}.${input}`);
        }
      };
      const saveSetting = (node: Node, channelName: string) => {
        const input = node.inputs[0];
        input.label = channelName;
        const names = (node.properties.fil_channel_names ??= {}) as Record<string, string>;
        names[input.name] = channelName;
      };

      const unet = make("UNETLoader", [40, 40]);
      const clip = make("CLIPLoader", [40, 360]);
      const vae = make("VAELoader", [40, 680]);
      const lora = make("LoraLoaderModelOnly", [380, 40]);
      const raw = make("Krea2ModelSampling", [680, 40]);
      const turbo = make("Krea2ModelSampling", [680, 340]);
      const positive = make("CLIPTextEncode", [380, 520]);
      const negative = make("CLIPTextEncode", [380, 770]);
      const latent = make("EmptyLatentImage", [1060, 720]);
      const seed = make("FiLSeed", [40, 1080]);
      const stepCount = make("PrimitiveInt", [380, 1080]);
      const seedChannel = make("FiLChannel", [680, 1080]);
      const stepsChannel = make("FiLChannel", [940, 1080]);
      const sampler = make("FiLTwoStageSamplerV2", [1350, 250]);
      const saver = make("SaveImage", [1860, 250]);
      const frames = async (count: number) => {
        for (let index = 0; index < count; index++) await new Promise((resolve) => requestAnimationFrame(resolve));
      };
      await frames(12);

      byWidget(unet, "unet_name", "Krea2\\RAW\\krea2RawInt8_v10.safetensors");
      byWidget(unet, "weight_dtype", "default");
      byWidget(clip, "clip_name", "Krea2\\qwen3vl_4b_fp8_scaled.safetensors");
      byWidget(clip, "type", "krea2");
      byWidget(clip, "device", "default");
      byWidget(vae, "vae_name", "Wan2_1_VAE_fp32.safetensors");
      byWidget(lora, "lora_name", "Krea2\\krea2_turbo_distill_r256.safetensors");
      byWidget(lora, "strength_model", 1);
      byWidget(raw, "sampling_mode", "raw_dynamic");
      byWidget(turbo, "sampling_mode", "turbo_fixed");
      for (const modelSampling of [raw, turbo]) {
        byWidget(modelSampling, "width", 256);
        byWidget(modelSampling, "height", 256);
        byWidget(modelSampling, "manual_shift", 1.15);
      }
      byWidget(positive, "text", "A red apple on a plain white background, centered studio photograph.");
      byWidget(negative, "text", "");
      byWidget(latent, "width", 256);
      byWidget(latent, "height", 256);
      byWidget(latent, "batch_size", 1);
      byWidget(seed, "seed", 42);
      byWidget(stepCount, "value", 4);
      byWidget(sampler, "handoff_percent", 50);
      byWidget(sampler, "stage1_steps", 52);
      byWidget(sampler, "stage2_steps", 2);
      byWidget(sampler, "stage1_cfg", 3.5);
      byWidget(sampler, "stage2_cfg", 1);
      byWidget(sampler, "final_width", 0);
      byWidget(sampler, "final_height", 0);
      byWidget(sampler, "preview_method", "none");
      byWidget(saver, "filename_prefix", `channel_real_model/seed_42_${Date.now()}`);

      saveSetting(seedChannel, "SEED");
      saveSetting(stepsChannel, "stage1_steps");
      wire(unet, "MODEL", lora, "model");
      wire(lora, "MODEL", raw, "model");
      wire(lora, "MODEL", turbo, "model");
      wire(clip, "CLIP", positive, "clip");
      wire(clip, "CLIP", negative, "clip");
      wire(raw, "MODEL", sampler, "stage1_model");
      wire(turbo, "MODEL", sampler, "stage2_model");
      wire(positive, "CONDITIONING", sampler, "positive");
      wire(negative, "CONDITIONING", sampler, "negative");
      wire(vae, "VAE", sampler, "vae");
      wire(latent, "LATENT", sampler, "latent");
      wire(seed, "SEED", seedChannel, "value.value0");
      wire(stepCount, "INT", stepsChannel, "value.value0");
      wire(sampler, "image", saver, "images");

      const subs = (sampler.properties.fil_wireless ??= {}) as { subs?: Record<string, string> };
      subs.subs = { seed: "SEED", stage1_steps: "stage1_steps" };
      await frames(30);
      const links = [
        { name: "seed", id: String(seed.id) },
        { name: "stage1_steps", id: String(stepCount.id) },
      ];
      return { seedChannel: seedChannel.id, stepsChannel: stepsChannel.id, sampler: sampler.id,
        saver: saver.id, filenamePrefix: saver.widgets.find((item) => item.name === "filename_prefix")?.value,
        links, locks: sampler.widgets.filter((widget) => widget.disabled).map((widget) => widget.name) };
    });

    await expect.poll(() => page.evaluate((id) => {
      const node = (window.app.graph._nodes as Array<{ id: number; widgets: Array<{ name: string; disabled?: boolean }> }>).find((item) => item.id === id);
      return node?.widgets.filter((widget) => widget.disabled).map((widget) => widget.name).sort() ?? [];
    }, setup.sampler)).toEqual(["seed", "stage1_steps"]);
    const promptResponse = page.waitForResponse((response) =>
      new URL(response.url()).pathname.endsWith("/prompt") && response.request().method() === "POST",
      { timeout: 15_000 },
    );
    await page.evaluate(async () => {
      const app = window.app as unknown as {
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      await app.queuePrompt(0, 1);
    });
    const response = await promptResponse;
    expect(response.ok()).toBeTruthy();
    const accepted = await response.json() as { prompt_id?: string };
    expect(accepted.prompt_id).toBeTruthy();
    const submission = { id: accepted.prompt_id as string };

    let outcome: { status: string; images?: Array<{ filename: string; subfolder: string; type: string }>; prompt?: Record<string, { inputs: Record<string, unknown> }>; error?: unknown } | undefined;
    await expect.poll(async () => page.evaluate(async (id) => {
      const response = await fetch(`/history/${encodeURIComponent(id)}`);
      if (!response.ok) return undefined;
      const body = await response.json() as Record<string, { status?: { status_str?: string; messages?: unknown[] }; outputs?: Record<string, { images?: Array<{ filename: string; subfolder: string; type: string }> }>; prompt?: unknown[] }>;
      const entry = body[id];
      if (!entry?.status?.status_str) return undefined;
      const images = Object.values(entry.outputs ?? {}).flatMap((output) => output.images ?? []);
      const prompt = entry.prompt?.[2] as Record<string, { inputs: Record<string, unknown> }> | undefined;
      return { status: entry.status.status_str, images, prompt };
    }, submission.id), { timeout: 540_000, intervals: [2_000, 4_000, 8_000] }).toMatchObject({ status: "success" });
    outcome = await page.evaluate(async (id) => {
      const response = await fetch(`/history/${encodeURIComponent(id)}`);
      const body = await response.json() as Record<string, { status?: { status_str?: string; messages?: unknown[] }; outputs?: Record<string, { images?: Array<{ filename: string; subfolder: string; type: string }> }>; prompt?: unknown[] }>;
      const entry = body[id];
      return { status: entry.status?.status_str ?? "unknown",
        images: Object.values(entry.outputs ?? {}).flatMap((output) => output.images ?? []),
        prompt: entry.prompt?.[2] as Record<string, { inputs: Record<string, unknown> }> | undefined,
        error: entry.status?.messages?.filter((message) => JSON.stringify(message).includes("error")) };
    }, submission.id);
    expect(outcome.images?.length ?? 0).toBeGreaterThan(0);
    const samplerInputs = outcome.prompt?.[String(setup.sampler)]?.inputs;
    expect(samplerInputs?.seed).toEqual([setup.links[0].id, 0]);
    expect(samplerInputs?.stage1_steps).toEqual([setup.links[1].id, 0]);
    for (const name of ["stage2_steps", "final_width", "final_height"]) {
      expect(typeof samplerInputs?.[name]).toBe("number");
    }
  } finally {
    await closeScratchWorkflow(page);
    if (settings.enabled !== undefined) {
      await page.evaluate(async (enabled) => {
        const setting = (window.app as unknown as { extensionManager: { setting: {
          set(id: string, value: unknown): Promise<void>;
        } } }).extensionManager.setting;
        await setting.set("FiL_Design_ImageMind.Wireless.Enabled", enabled);
      }, settings.enabled);
    }
  }
});
