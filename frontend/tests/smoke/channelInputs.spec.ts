import { writeFileSync } from "node:fs";
import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

test.beforeEach(async ({ page }) => {
  await page.route("**/settings", async route => {
    if (route.request().method() !== "GET") return route.fulfill({ json: {} });
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(), "FiL_Design_ImageMind.Wireless.WidgetFeeds": true,
    } });
  });
});

test("all installed ImageMind input slots route through Channel and preserve local values", async ({ page }, testInfo) => {
  test.setTimeout(180_000);
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const result = await page.evaluate(async () => {
      type Slot = { name: string; type: string; label?: string; link?: number | null; widget?: { name?: string } | null };
      type Node = {
        id: number; comfyClass: string; inputs: Slot[]; outputs: Slot[];
        widgets?: Array<{ name: string; value: unknown }>;
        properties: Record<string, unknown>;
        connect(output: number, target: Node, input: number): unknown;
      };
      const app = window.app as unknown as {
        graph: { _nodes: Node[]; add(n: Node): void; remove(n: Node): void; links: Record<string, unknown> };
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const registry = await (await fetch("/fil_design_imagemind/node_contracts")).json();
      const report: Array<{ node: string; input: string; type: string; automatic: string; manual: string; local: boolean; restored: boolean }> = [];
      const failures: string[] = [];
      const skipped: string[] = [];
      type Captured = { output: Record<string, { inputs: Record<string, unknown> }> };
      let captured: Captured | undefined;
      const original = app.api.queuePrompt;
      app.api.queuePrompt = (...args) => {
        captured = args[1] as typeof captured;
        return { prompt_id: "channel-input-smoke", number: 0, node_errors: {} };
      };
      const prompt = async (node: Node, name: string) => {
        captured = undefined;
        await app.queuePrompt(0, 1);
        return (captured as Captured | undefined)?.output[String(node.id)]?.inputs[name];
      };
      const linkedNames = (node: Node, source: Node) => Object.entries(captured?.output[String(node.id)]?.inputs ?? {})
        .filter(([, v]) => Array.isArray(v) && String(v[0]) === String(source.id) && v[1] === 0).map(([name]) => name);
      const make = (name: string) => {
        const node = window.LiteGraph.createNode(name) as Node;
        if (!node) throw new Error(`${name} did not instantiate`);
        app.graph.add(node);
        return node;
      };
      try {
        for (const nodeType of Object.keys(registry.node_ids)) {
          if (nodeType === "FiLChannel") continue;
          const receiver = make(nodeType);
          // Async panels can establish their initial subscriptions and slot state on mount.
          for (let i = 0; i < 3; i++) await new Promise((r) => requestAnimationFrame(r));
          // Real host slots include expanded autogrow entries and widget receipts.
          for (const input of [...receiver.inputs]) {
            if (input.type === "COMFY_AUTOGROW_V3") continue;
            if (typeof input.type !== "string" || input.type.includes(",")) {
              skipped.push(`${nodeType}.${input.name}: ${String(input.type)}`);
              continue;
            }
            const source = make("FiLSeed");
            // A typed frontend fixture; the queue interceptor prevents execution.
            source.outputs[0].type = input.type;
            source.outputs[0].name = input.name;
            source.outputs[0].label = input.name;
            const channel = make("FiLChannel");
            const slot = channel.inputs.findIndex(i => i.name === "value.value0");
            if (slot < 0) throw new Error("Missing Channel value input");
            channel.inputs[slot].label = input.name;
            source.connect(0, channel, slot);
            for (let i = 0; i < 3; i++) await new Promise((r) => requestAnimationFrame(r));
            const localValues = () => receiver.widgets?.filter((w) =>
              receiver.inputs.some((slot) => slot.name === w.name) &&
              !["seed", "noise_seed", "control_after_generate"].includes(w.name)).map((w) => [w.name, w.value]);
            const before = JSON.stringify(localValues());
            const eligible = receiver.inputs.filter((i) => i.type === input.type &&
              (!i.widget || i.name.trim().toLowerCase() === input.name.trim().toLowerCase()));
            const expected = [String(source.id), 0];
            receiver.properties.fil_wireless = {};
            // Show Any keeps text for manual entry and existing workflows only.
            // Neither Channel mode may silently create a second input.
            const manualOnly = nodeType === "FiLShowAny" && input.name === "text";
            const localText = receiver.widgets?.find(w => w.name === "text")?.value;
            const auto = await prompt(receiver, input.name);
            const autoLinked = JSON.stringify(auto) === JSON.stringify(expected);
            const autoDestinations = linkedNames(receiver, source);
            receiver.properties.fil_wireless = { subs: { [input.name]: input.name } };
            const manual = await prompt(receiver, input.name);
            const manualLinked = JSON.stringify(manual) === JSON.stringify(expected);
            const received = linkedNames(receiver, source);
            if (manualOnly) {
              if (typeof localText !== "string" || auto !== localText || manual !== localText ||
                  autoDestinations.length || received.length) {
                failures.push(`${nodeType}.text: Channel must preserve local text ${JSON.stringify({ localText, auto, manual, autoDestinations, received })}`);
              }
            } else {
              if (eligible.length === 1 && !autoLinked) failures.push(`${nodeType}.${input.name}: automatic delivery missing ${JSON.stringify({ auto, source: source.outputs[0].type, channel: channel.inputs[slot].label, receiver: receiver.inputs.map((i) => ({ name: i.name, type: i.type, widget: i.widget })) })}`);
              if (eligible.length > 1 && autoLinked) failures.push(`${nodeType}.${input.name}: ambiguous inputs auto-filled`);
              if (!manualLinked) failures.push(`${nodeType}.${input.name}: explicit delivery missing (${JSON.stringify(manual)})`);
              if (received.length !== 1 || received[0] !== input.name) failures.push(`${nodeType}.${input.name}: unexpected destinations ${received.join(", ")}`);
            }
            const restored = receiver.inputs.every((i) => i.link == null);
            if (!restored) failures.push(`${nodeType}.${input.name}: temporary wire survived prompt`);
            // Core may randomize native seed widgets during queue, so exclude their cycles.
            const local = before === JSON.stringify(localValues());
            if (!local) failures.push(`${nodeType}.${input.name}: local non-seed values changed`);
            report.push({ node: nodeType, input: input.name, type: input.type,
              automatic: manualOnly ? "LOCAL" : autoLinked ? "PASS" : eligible.length > 1 ? "AMBIGUOUS" : "FAIL",
              manual: manualOnly ? "LOCAL" : manualLinked ? "PASS" : "FAIL", local, restored });
            receiver.properties.fil_wireless = {};
            app.graph.remove(channel);
            app.graph.remove(source);
          }
          app.graph.remove(receiver);
        }
      } finally { app.api.queuePrompt = original; }
      return { report, failures, skipped };
    });
    writeFileSync(testInfo.outputPath("channel-input-matrix.json"), JSON.stringify(result, null, 2));
    console.log(`Input matrix: ${result.report.length} slots, ${new Set(result.report.map((r) => r.node)).size} nodes, types: ${[...new Set(result.report.map((r) => r.type))].join(", ")}`);
    expect(result.failures).toEqual([]);
    expect(result.skipped).toEqual([]);
  } finally { await closeScratchWorkflow(page); }
});

test("real primitive sources feed INT, FLOAT, BOOLEAN and STRING fields and lock native controls", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  try {
    const ids = await page.evaluate(async () => {
      type Node = { id: number; inputs: Array<{ name: string }>; widgets: Array<{ name: string; value: unknown }>; connect(s: number, t: Node, i: number): unknown };
      const make = (type: string) => {
        const n = window.LiteGraph.createNode(type) as Node;
        if (!n) throw new Error(`${type} is unavailable`);
        window.app.graph.add(n);
        return n;
      };
      const sampler = make("KSampler"), twoStage = make("FiLTwoStageSamplerV2"), encoder = make("CLIPTextEncode");
      const cases = [
        { type: "PrimitiveInt", target: sampler, name: "steps" },
        { type: "PrimitiveFloat", target: sampler, name: "cfg" },
        { type: "PrimitiveBoolean", target: twoStage, name: "zero_negative_stage2" },
        { type: "PrimitiveString", target: encoder, name: "text" },
      ];
      return cases.map((c) => {
        const source = make(c.type), channel = make("FiLChannel");
        const slot = channel.inputs.findIndex(i => i.name === "value.value0");
        if (slot < 0) throw new Error("Missing Channel value input");
        (channel.inputs[slot] as { label?: string }).label = c.name;
        source.connect(0, channel, slot);
        return { source: source.id, target: c.target.id, channel: channel.id, name: c.name };
      });
    });
    await expect.poll(() => page.evaluate((ids) => ids.map((c) => {
      const node = window.app.graph._nodes.find((n) => (n as { id: number }).id === c.target) as { widgets: Array<{ name: string; disabled?: boolean }> };
      return node.widgets.find((w) => w.name === c.name)?.disabled;
    }), ids)).toEqual([true, true, true, true]);
    const domControls = await page.evaluate((ids) => ids.map((c) => {
      const node = window.app.graph._nodes.find((n) => (n as { id: number }).id === c.target) as {
        widgets: Array<{ name: string; element?: HTMLElement }>;
      };
      const element = node.widgets.find((w) => w.name === c.name)?.element;
      const control = element?.matches("input,textarea,select") ? element : element?.querySelector("input,textarea,select");
      return { name: c.name, disabled: (control as HTMLInputElement | null)?.disabled };
    }), ids);
    expect(domControls.filter((c) => c.disabled !== undefined).every((c) => c.disabled)).toBe(true);
    expect(domControls.find((c) => c.name === "text")?.disabled).toBe(true);
    const prompt = await page.evaluate(async () => {
      const app = window.app as unknown as { api: { queuePrompt: (...a: unknown[]) => unknown }; queuePrompt: (...a: unknown[]) => Promise<unknown> };
      const original = app.api.queuePrompt;
      let captured: unknown;
      app.api.queuePrompt = (...args) => { captured = args[1]; return { prompt_id: "channel-primitive-smoke", node_errors: {}, number: 0 }; };
      try { await app.queuePrompt(0, 1); } finally { app.api.queuePrompt = original; }
      return (captured as { output: Record<string, { inputs: Record<string, unknown> }> }).output;
    });
    for (const c of ids) expect(prompt[String(c.target)].inputs[c.name]).toEqual([String(c.source), 0]);
    await page.evaluate((ids) => {
      for (const c of ids) {
        const channel = window.app.graph._nodes.find((n) => (n as { id: number }).id === c.channel) as { inputs: Array<{ name: string }>; disconnectInput(i: number): void };
        channel.disconnectInput(channel.inputs.findIndex(i => i.name === "value.value0"));
      }
    }, ids);
    await expect.poll(() => page.evaluate((ids) => ids.map((c) => {
      const node = window.app.graph._nodes.find((n) => (n as { id: number }).id === c.target) as { widgets: Array<{ name: string; disabled?: boolean }> };
      return Boolean(node.widgets.find((w) => w.name === c.name)?.disabled);
    }), ids)).toEqual([false, false, false, false]);
    expect(await page.evaluate((ids) => {
      const c = ids.find((item) => item.name === "text")!;
      const node = window.app.graph._nodes.find((n) => (n as { id: number }).id === c.target) as {
        widgets: Array<{ name: string; element?: HTMLElement }>;
      };
      const element = node.widgets.find((w) => w.name === c.name)?.element;
      const control = element?.matches("textarea") ? element : element?.querySelector("textarea");
      return (control as HTMLTextAreaElement | null)?.disabled;
    }, ids)).toBe(false);
  } finally { await closeScratchWorkflow(page); }
});
