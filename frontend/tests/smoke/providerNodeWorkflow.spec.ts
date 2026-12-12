import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

test("Provider Loader exposes local providers and preserves its selected config", async ({ page }, testInfo) => {
  if (testInfo.project.name === "nodes2") {
    await page.route("**/settings", async (route) => {
      if (route.request().method() !== "GET") return route.fulfill({ json: {} });
      const response = await route.fetch();
      return route.fulfill({ response, json: { ...await response.json(), "Comfy.VueNodes.Enabled": true } });
    });
  }
  if (process.env.FIL_SMOKE_DIST) {
    await page.route("**/extensions/FiL_Design_ImageMind/fil_design_imagemind.js*", (route) =>
      route.fulfill({ path: resolve(process.env.FIL_SMOKE_DIST!, "fil_design_imagemind.js"), contentType: "text/javascript" }));
  }

  // Model catalogue responses are deterministic and local to this test. No
  // provider account, external request, or inference job is needed.
  await page.route("**/fil_design_imagemind/models/**", async (route) => {
    const provider = new URL(route.request().url()).pathname.split("/").at(-1);
    const forced = new URL(route.request().url()).searchParams.get("force") === "1";
    const available = provider === "vllm" || provider === "lmstudio" || (provider === "ollama" && forced);
    const model = `smoke-${provider}-model`;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        models: available ? [model] : [],
        status: available ? "available" : "offline",
        message: available ? "" : `${provider} is unavailable in this smoke test`,
        vision_models: [], nsfw_models: [], verified_models: [], audio_models: [],
      }),
    });
  });

  await page.goto("/");
  await openBlankWorkflow(page);
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const nodeId = await page.evaluate(() => {
      const node = window.LiteGraph.createNode("FiLProviderLoader") as { id: number; pos: [number, number] };
      if (!node) throw new Error("FiLProviderLoader is unavailable");
      node.pos = [60, 60];
      window.app.graph.add(node);
      return node.id;
    });

    const loader = page.locator(".fil-provider-root");
    const trigger = loader.locator(".picker-trigger-btn");
    await expect(trigger).toBeVisible();
    await trigger.click();

    const sort = page.locator(".pmp-sort select");
    await expect(sort).toBeVisible();
    expect(await sort.evaluate((select: HTMLSelectElement) =>
      Array.from(select.options).every((option) => getComputedStyle(option).textAlign === "start"),
    )).toBe(true);
    await sort.selectOption("name-desc");

    const ollamaRow = page.locator(".fb-row").filter({ hasText: "Ollama" });
    await ollamaRow.click();
    await expect(page.locator(".pmp-badge.error")).toContainText("unavailable in this smoke test");
    await expect(page.locator(".pmp-badge.online")).toHaveCount(0);
    await page.getByRole("button", { name: /Refresh/ }).click();
    await expect(page.locator(".fb-card").filter({ hasText: "smoke-ollama-model" })).toBeVisible();

    await page.locator(".fb-row").filter({ hasText: "vLLM (server)" }).click();
    const modelCard = page.locator(".fb-card").filter({ hasText: "smoke-vllm-model" });
    await expect(modelCard).toBeVisible();
    const toolbar = await page.locator(".fb-bar").evaluate((bar) => {
      const search = bar.querySelector(".fb-search-input")!.getBoundingClientRect();
      const view = bar.querySelector(".fb-seg")!.getBoundingClientRect();
      return { width: search.width, separated: search.right <= view.left || search.bottom <= view.top };
    });
    expect(toolbar.width).toBeGreaterThanOrEqual(160);
    expect(toolbar.separated).toBe(true);
    await page.screenshot({ path: testInfo.outputPath("provider-picker-vllm.png") });
    await modelCard.click();
    await page.getByRole("button", { name: /Use this model/ }).click();

    await expect(trigger).toContainText("vLLM");
    await expect(trigger).toContainText("smoke-vllm-model");
    await expect(loader.getByRole("switch")).toHaveCount(0);

    await trigger.click();
    await expect(sort).toHaveValue("name-desc");
    await page.locator(".fb-row").filter({ hasText: "LM Studio" }).click();
    const lmStudioCard = page.locator(".fb-card").filter({ hasText: "smoke-lmstudio-model" });
    await expect(lmStudioCard).toBeVisible();
    await lmStudioCard.click();
    await page.getByRole("button", { name: /Use this model/ }).click();
    await expect(trigger).toContainText("LM Studio");
    await expect(trigger).toContainText("smoke-lmstudio-model");
    await trigger.click();
    await page.locator(".fb-row").filter({ hasText: "vLLM (server)" }).click();
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(trigger).toContainText("smoke-lmstudio-model");

    const unload = loader.getByRole("switch", { name: /Unload LLM after prompt/ });
    await unload.click();

    await loader.getByRole("button", { name: /Advanced Parameters/ }).click();
    const temperature = loader.getByRole("textbox", { name: /Temperature/ });
    await temperature.fill("1.25");
    await temperature.press("Enter");
    const maxTokens = loader.getByRole("textbox", { name: /Max tokens/ });
    await maxTokens.fill("512");
    await maxTokens.press("Enter");

    const savedGraph = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
      };
      const legacyRefresh = node.widgets.find((widget) => widget.name === "refresh_models");
      if (!legacyRefresh) throw new Error("Legacy refresh_models widget is missing");
      legacyRefresh.value = true;
      return window.app.graph.serialize?.();
    }, nodeId);
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate((id) => {
      const node = window.app.graph._nodes.find((item) => (item as { id: number }).id === id) as {
        widgets: Array<{ name: string; value: unknown }>;
        _filProviderState?: { nodeState: Record<string, unknown> };
      } | undefined;
      if (!node) throw new Error("Provider Loader did not return after workflow reload");
      return {
        widgets: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        state: node._filProviderState?.nodeState,
      };
    }, nodeId);

    expect(restored.widgets.provider).toBe("lmstudio");
    expect(restored.widgets.model).toBe("smoke-lmstudio-model");
    expect(restored.widgets.unload_llm).toBe(true);
    expect(restored.widgets.temperature).toBe(1.25);
    expect(restored.widgets.max_tokens).toBe(512);
    expect(restored.widgets.refresh_models).toBe(true);
    expect(restored.state).toMatchObject({
      provider: "lmstudio",
      model: "smoke-lmstudio-model",
      unload_llm: true,
      temperature: 1.25,
      max_tokens: 512,
    });
    await page.screenshot({ path: testInfo.outputPath("provider-restored.png") });

    const promptInputs = await page.evaluate(async () => {
      const app = window.app as unknown as {
        api: { queuePrompt: (...args: unknown[]) => unknown };
        queuePrompt: (...args: unknown[]) => Promise<unknown>;
      };
      const original = app.api.queuePrompt;
      let inputs: Record<string, unknown> | undefined;
      app.api.queuePrompt = (...args: unknown[]) => {
        const prompt = args[1] as { output: Record<string, { class_type: string; inputs: Record<string, unknown> }> };
        const provider = Object.entries(prompt.output).find(([, value]) => value.class_type === "FiLProviderLoader");
        if (!provider) throw new Error("Provider Loader was missing from the queued prompt");
        inputs = provider[1].inputs;
        return { prompt_id: "provider-smoke", number: 0, node_errors: {} };
      };
      try {
        await app.queuePrompt(0, 1);
      } finally {
        app.api.queuePrompt = original;
      }
      return inputs;
    });

    expect(promptInputs).toMatchObject({
      provider: "lmstudio",
      model: "smoke-lmstudio-model",
      unload_llm: true,
      temperature: 1.25,
      max_tokens: 512,
      refresh_models: true,
    });
    expect(promptRequests, "the smoke test must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
