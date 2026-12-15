import { readFileSync, writeFileSync } from "node:fs";
import { test, expect } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("multiple Channel assignments and names survive a saved workflow round trip", async ({ page }, testInfo) => {
  test.setTimeout(90_000);
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const before = await page.evaluate(async () => {
      type Node = {
        pos: [number, number];
        id: number; comfyClass: string; inputs: Array<{ name: string; label?: string; link?: number | null }>;
        outputs: Array<{ name: string; label?: string }>; widgets: Array<{ name: string; value: unknown; disabled?: boolean }>;
        properties: Record<string, unknown>; connect(s: number, target: Node, i: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const frames = async (count: number) => {
        for (let i = 0; i < count; i++) await new Promise((resolve) => requestAnimationFrame(resolve));
      };
      const seed = make("FiLSeed", [60, 70]);
      const sampler = make("FiLTwoStageSamplerV2", [1080, 60]);
      const steps = make("PrimitiveInt", [60, 340]);
      const nativeSampler = make("KSampler", [1080, 500]);
      const textSource = make("PrimitiveString", [60, 620]);
      const encoder = make("CLIPTextEncode", [1520, 60]);
      const boolean = make("PrimitiveBoolean", [600, 340]);
      const channels = [
        { name: "SEED", source: seed, target: sampler, input: "seed" },
        { name: "STEPS", source: steps, target: nativeSampler, input: "steps" },
        { name: "text", source: textSource, target: encoder, input: "text" },
        { name: "zero_negative_stage2", source: boolean, target: sampler, input: "zero_negative_stage2" },
      ].map((item, index) => {
        const channel = make("FiLChannel", [510 + (index % 2) * 390, 70 + Math.floor(index / 2) * 340]);
        const index0 = channel.inputs.findIndex(slot => slot.name === "value.value0");
        if (index0 < 0) throw new Error("Missing first Channel socket");
        channel.inputs[index0].label = item.name;
        const properties = channel.properties;
        const savedNames = (properties.fil_channel_names ??= {}) as Record<string, string>;
        savedNames[channel.inputs[index0].name] = item.name;
        item.source.connect(0, channel, index0);
        const receiverProps = item.target.properties;
        const wireless = (receiverProps.fil_wireless ??= {}) as { subs?: Record<string, string> };
        (wireless.subs ??= {})[item.input] = item.name;
        return { name: item.name, channelId: channel.id, sourceId: item.source.id,
          targetId: item.target.id, input: item.input };
      });
      const seedState = sampler.properties.fil_wireless as { subs: Record<string, string> };
      seedState.subs.seed = "SEED";
      await frames(8);
      const graph = window.app.graph as unknown as { serialize(): unknown };
      return { channels, graph: graph.serialize(), localValues: {
        steps: nativeSampler.widgets.find((widget) => widget.name === "steps")?.value,
        cfg: nativeSampler.widgets.find((widget) => widget.name === "cfg")?.value,
      } };
    });

    const workflowPath = testInfo.outputPath("channel-multiple-workflow.json");
    writeFileSync(workflowPath, `${JSON.stringify(before.graph, null, 2)}\n`, "utf8");
    const savedWorkflow = JSON.parse(readFileSync(workflowPath, "utf8"));
    await page.evaluate(async (workflow) => {
      await window.app.loadGraphData?.(workflow);
    }, savedWorkflow);
    // Wireless locks settle on the graph synchronizer's own clock, independent of FPS.
    await expect.poll(() => page.evaluate((channels) => {
      const nodes = window.app.graph._nodes as Array<{
        id: number; widgets: Array<{ name: string; disabled?: boolean }>;
      }>;
      return channels.map(({ targetId, input }) =>
        nodes.find(node => node.id === targetId)?.widgets.find(widget => widget.name === input)?.disabled ?? false);
    }, before.channels)).toEqual([true, true, true, true]);

    const after = await page.evaluate(async ({ channels, localValues }) => {
      type Node = {
        id: number; inputs: Array<{ name: string; label?: string; link?: number | null }>; widgets: Array<{ name: string; value: unknown; disabled?: boolean }>;
        properties: Record<string, unknown>;
      };
      const nodes = window.app.graph._nodes as Node[];
      const nodeFor = (id: number) => {
        const node = nodes.find((candidate) => candidate.id === id);
        if (!node) throw new Error(`node ${id} did not load from the saved workflow`);
        return node;
      };
      const graph = window.app.graph as unknown as { links: Record<string, { origin_id: number }> };
      const restoredChannels = channels.map((channel) => {
        const node = nodeFor(channel.channelId);
        const input = node.inputs.find((slot) => slot.name === "value.value0");
        return { name: input?.label, linkRestored: input?.link != null,
          sourceRestored: input?.link != null && graph.links[String(input.link)]?.origin_id === channel.sourceId };
      });
      const sampler = nodeFor(channels.find((channel) => channel.input === "seed")!.targetId);
      const native = nodeFor(channels.find((channel) => channel.input === "steps")!.targetId);
      const text = nodeFor(channels.find((channel) => channel.input === "text")!.targetId);
      const bool = nodeFor(channels.find((channel) => channel.input === "zero_negative_stage2")!.targetId);
      const widgetsLocked = [sampler, native, text, bool].map((node, i) => {
        const name = ["seed", "steps", "text", "zero_negative_stage2"][i];
        return node.widgets.find((widget) => widget.name === name)?.disabled ?? false;
      });
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let prompt: { output: Record<string, { inputs: Record<string, unknown> }> } | undefined;
      app.api.queuePrompt = (...args) => {
        prompt = args[1] as typeof prompt;
        return { prompt_id: "channel-workflow-roundtrip", number: 0, node_errors: {} };
      };
      try { await app.queuePrompt(0, 1); }
      finally { app.api.queuePrompt = original; }
      if (!prompt) throw new Error("workflow did not produce a prompt");
      const links = channels.map((channel) => ({
        input: channel.input,
        value: prompt!.output[String(channel.targetId)]?.inputs[channel.input],
        expected: [String(channel.sourceId), 0],
      }));
      const restoredAfterPrompt = channels.every((channel) => {
        const input = nodeFor(channel.channelId).inputs.find((slot) => slot.name === "value.value0");
        return input?.link != null && graph.links[String(input.link)]?.origin_id === channel.sourceId;
      }) && channels.every((channel) => nodeFor(channel.targetId).inputs.every((input) => input.link == null));
      const restoredWidgets = {
        steps: native.widgets.find((widget) => widget.name === "steps")?.value,
        cfg: native.widgets.find((widget) => widget.name === "cfg")?.value,
      };
      return { nodes: nodes.length, restoredChannels, widgetsLocked, links, restoredAfterPrompt,
        localValuesPreserved: JSON.stringify(restoredWidgets) === JSON.stringify(localValues) };
    }, { channels: before.channels, localValues: before.localValues });

    expect(after.nodes).toBe(11);
    expect(after.restoredChannels).toEqual(before.channels.map((channel) => ({ name: channel.name, linkRestored: true, sourceRestored: true })));
    expect(after.widgetsLocked).toEqual([true, true, true, true]);
    expect(after.links.every((link) => JSON.stringify(link.value) === JSON.stringify(link.expected))).toBe(true);
    expect(after.restoredAfterPrompt).toBe(true);
    expect(after.localValuesPreserved).toBe(true);
  } finally { await closeScratchWorkflow(page); }
});
