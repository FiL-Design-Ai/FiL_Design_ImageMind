import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Ultimate Upscale executes its no-model path in ComfyUI", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const before = await page.request.get("/queue");
    expect(before.ok()).toBeTruthy();
    const queue = await before.json() as { queue_running: unknown[]; queue_pending: unknown[] };
    expect(queue.queue_running).toHaveLength(0);
    expect(queue.queue_pending).toHaveLength(0);

    await page.evaluate(async () => {
      type BasicNode = {
        id: number; pos: [number, number]; inputs: Array<{ name: string }>;
        outputs: Array<{ name: string }>; widgets?: Array<{ name: string; value: unknown }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as BasicNode | null;
        if (!node) throw new Error(`${type} failed to instantiate`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const source = make("EmptyImage", [40, 80]);
      for (const widget of source.widgets ?? []) {
        if (widget.name === "width" || widget.name === "height") widget.value = 64;
        if (widget.name === "batch_size") widget.value = 1;
      }
      const upscaler = make("FiLUltimateUpscale", [500, 80]);
      const viewer = make("FiLShowAny", [1000, 80]);
      const link = (from: BasicNode, output: string, to: BasicNode, input: string) => {
        const out = from.outputs.findIndex((slot) => slot.name.toLowerCase() === output.toLowerCase());
        const into = to.inputs.findIndex((slot) => slot.name.toLowerCase() === input.toLowerCase());
        if (out < 0 || into < 0) throw new Error(`Missing ${output} → ${input} sockets`);
        from.connect(out, to, into);
      };
      link(source, "IMAGE", upscaler, "image");
      link(upscaler, "image", viewer, "source");
      for (let i = 0; i < 60; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      window.app.canvas?.centerOnNode?.(upscaler);
      window.app.canvas?.setDirty?.(true, true);
    });

    const responseWait = page.waitForResponse((response) =>
      new URL(response.url()).pathname.endsWith("/prompt") && response.request().method() === "POST",
      { timeout: 15_000 },
    );
    await page.evaluate(async () => {
      const app = window.app as unknown as { queuePrompt: (...args: unknown[]) => Promise<unknown> };
      await app.queuePrompt(0, 1);
    });
    const response = await responseWait;
    expect(response.ok()).toBeTruthy();
    const accepted = await response.json() as { prompt_id?: string };
    expect(accepted.prompt_id).toBeTruthy();

    await expect.poll(async () => {
      const historyResponse = await page.request.get(`/history/${encodeURIComponent(accepted.prompt_id!)}`);
      if (!historyResponse.ok()) return undefined;
      const history = await historyResponse.json() as Record<string, {
        status?: { status_str?: string; messages?: unknown[] };
        outputs?: Record<string, { text?: string[]; data_type?: string[] }>;
      }>;
      const entry = history[accepted.prompt_id!];
      if (!entry?.status?.status_str) return undefined;
      const output = Object.values(entry.outputs ?? {}).find((item) => item.text?.length);
      return { status: entry.status.status_str, text: output?.text?.[0], dataType: output?.data_type?.[0] };
    }, { timeout: 60_000, intervals: [500, 1000, 2000] }).toMatchObject({
      status: "success",
      dataType: "IMAGE",
      text: expect.stringContaining("IMAGE TENSOR [B=1, H=128, W=128, C=3]"),
    });
  } finally {
    await closeScratchWorkflow(page).catch(() => {});
  }
});
