import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Prompt Director dims its visible seed controls while a SEED widget feed is active", async ({ page }, testInfo) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  const previous = await page.evaluate(async () => {
    const setting = (window.app as unknown as { extensionManager: { setting: { get(id: string): unknown; set(id: string, value: unknown): Promise<void> } } }).extensionManager.setting;
    const enabled = setting.get("FiL_Design_ImageMind.Wireless.Enabled");
    const widgets = setting.get("FiL_Design_ImageMind.Wireless.WidgetFeeds");
    await setting.set("FiL_Design_ImageMind.Wireless.Enabled", true);
    await setting.set("FiL_Design_ImageMind.Wireless.WidgetFeeds", true);
    return { enabled, widgets };
  });
  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number; pos: [number, number]; inputs: { name: string }[]; widgets: Array<{ name: string; disabled?: boolean }>;
        connect(output: number, target: unknown, input: number): unknown; disconnectInput(input: number): void;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const source = make("FiLSeed", [40, 40]);
      const channel = make("FiLChannel", [360, 40]);
      const director = make("FiLPromptDirector", [720, 40]);
      source.connect(0, channel, channel.inputs.findIndex(slot => slot.name === "value.value0"));
      return { source: source.id, channel: channel.id, director: director.id };
    });
    const state = () => page.evaluate((ids) => {
      const node = window.app.graph._nodes.find((entry) => (entry as { id: number }).id === ids.director) as {
        widgets: Array<{ name: string; disabled?: boolean }>;
        inputs?: Array<{ name: string; link?: number | null }>;
        _filVueApps?: Record<string, { host: HTMLElement }>;
      };
      const host = Object.values(node._filVueApps ?? {})[0]?.host;
      const seed = host?.querySelector<HTMLInputElement>(".fil-w-numfield input");
      const after = host?.querySelector<HTMLSelectElement>(".fil-w-select select");
      return {
        settingFeeds: (window.app as unknown as { extensionManager: { setting: { get(id: string): unknown } } }).extensionManager.setting.get("FiL_Design_ImageMind.Wireless.WidgetFeeds"),
        wirelessMarker: [...((node as typeof node & { _filWirelessDrivenInputs?: Set<string> })._filWirelessDrivenInputs ?? [])],
        inputNames: node.inputs?.map((input) => ({ name: input.name, link: input.link })) ?? [],
        seedDisabled: seed?.disabled ?? false,
        afterDisabled: after?.disabled ?? false,
        seedClass: seed?.closest(".fil-w-numfield")?.className ?? "",
        afterClass: after?.closest(".fil-w-select")?.className ?? "",
      };
    }, ids);

    await expect.poll(async () => {
      const current = await state();
      return [current.settingFeeds, current.seedDisabled, current.afterDisabled];
    }).toEqual([true, true, true]);
    const locked = await state();
    expect(locked.seedClass).toContain("is-disabled");
    expect(locked.afterClass).toContain("is-disabled");
    await page.evaluate((id) => window.app.canvas?.centerOnNode?.(window.app.graph._nodes.find((node) => (node as { id: number }).id === id)), ids.director);
    await page.screenshot({ path: testInfo.outputPath("prompt-director-seed-locked.png"), animations: "disabled" });

    const promptInputs = await page.evaluate(async (ids) => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let captured: unknown;
      app.api.queuePrompt = (...args) => { captured = args[1]; return { prompt_id: "prompt-director-seed-smoke", number: 0, node_errors: {} }; };
      try { await app.queuePrompt(0, 1); } finally { app.api.queuePrompt = original; }
      const output = (captured as { output: Record<string, { inputs: Record<string, unknown> }> }).output;
      return output[String(ids.director)].inputs;
    }, ids);
    expect(promptInputs.seed).toEqual([String(ids.source), 0]);

    await page.evaluate(async () => {
      await (window.app as unknown as { extensionManager: { setting: { set(id: string, value: boolean): Promise<void> } } })
        .extensionManager.setting.set("FiL_Design_ImageMind.Wireless.WidgetFeeds", false);
    });
    console.log(`PROMPT_DIRECTOR_FEEDS_OFF=${JSON.stringify(await state())}`);
    // The seed still arrives through its socket, so it stays locked: only the
    // WidgetFeeds opt-in is off, and that opt-in never covered sockets. The
    // after-generate select follows the seed it controls, so it stays locked too.
    await expect.poll(async () => {
      const current = await state();
      return [current.settingFeeds, current.seedDisabled, current.afterDisabled];
    }).toEqual([false, true, true]);

    await page.evaluate(async () => {
      await (window.app as unknown as { extensionManager: { setting: { set(id: string, value: boolean): Promise<void> } } })
        .extensionManager.setting.set("FiL_Design_ImageMind.Wireless.WidgetFeeds", true);
    });
    await expect.poll(async () => {
      const current = await state();
      return [current.settingFeeds, current.seedDisabled, current.afterDisabled];
    }).toEqual([true, true, true]);
    await page.evaluate((id) => {
      const channel = window.app.graph._nodes.find((node) => (node as { id: number }).id === id) as { inputs: { name: string }[]; disconnectInput(index: number): void };
      channel.disconnectInput(channel.inputs.findIndex(slot => slot.name === "value.value0"));
    }, ids.channel);
    await expect.poll(async () => {
      const current = await state();
      return [current.seedDisabled, current.afterDisabled];
    }).toEqual([false, false]);
  } finally {
    await closeScratchWorkflow(page);
    await page.evaluate(async (previous) => {
      const setting = (window.app as unknown as { extensionManager: { setting: { set(id: string, value: unknown): Promise<void> } } }).extensionManager.setting;
      if (previous.enabled !== undefined) await setting.set("FiL_Design_ImageMind.Wireless.Enabled", previous.enabled);
      if (previous.widgets !== undefined) await setting.set("FiL_Design_ImageMind.Wireless.WidgetFeeds", previous.widgets);
    }, previous);
  }
});
