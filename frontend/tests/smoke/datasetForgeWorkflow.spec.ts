import { expect, test, type Page } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

async function configureRenderer(page: Page, vue: boolean) {
  await page.route("**/api/settings", async route => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    return route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": vue, "Comfy.Locale": "en",
      "FiL_Design_ImageMind.Language": "en",
    } });
  });
}

test("Dataset Forge syncs manual captions and image links through workflow reload", async ({ page }) => {
  await configureRenderer(page, false);
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog", exact: true });
  await page.addLocatorHandler(closeTemplates, async () => { await closeTemplates.click(); }, { times: 1 });
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: [number, number];
        inputs: Array<{ name: string; link: number | null }>;
        outputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const image = make("EmptyImage", [-360, 40]);
      const dataset = make("FiLDatasetForge", [40, 40]);
      const output = image.outputs.findIndex((item) => item.name === "IMAGE");
      const input = dataset.inputs.findIndex((item) => item.name === "image");
      if (output < 0 || input < 0) throw new Error("Missing EmptyImage -> Dataset Forge socket");
      image.connect(output, dataset, input);
      return { imageId: image.id, datasetId: dataset.id };
    });

    const panel = page.locator(".fil-ds-root");
    await panel.waitFor();
    await panel.getByRole("textbox", { name: /Dataset name/ }).fill("audit_set");
    await panel.getByRole("button", { name: "Manual", exact: true }).click();
    const captions = "a cyclist by a red wall\n---\na yellow bicycle in a studio";
    await panel.locator("textarea").fill(captions);
    await expect(panel.getByText(/Connect.*Provider Loader/)).toHaveCount(0);

    const graph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!graph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (saved) => window.app.loadGraphData?.(saved), graph);

    const restored = await page.evaluate(async ({ imageId, datasetId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const nodes = app.graph._nodes as Node[];
      const node = nodes.find((item) => item.id === datasetId);
      if (!node) throw new Error("Dataset Forge did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        hasImage: nodes.some((item) => item.id === imageId),
        imageLink: node.inputs.find((item) => item.name === "image")?.link,
        inputs: prompt.output[String(datasetId)]?.inputs,
      };
    }, ids);

    expect(restored.hasImage).toBe(true);
    expect(restored.imageLink).not.toBeNull();
    expect(restored.inputs?.dataset_name).toBe("audit_set");
    expect(restored.inputs?.captions).toBe(captions);
    expect(restored.inputs?.caption_source).toBe("manual");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});

test("Dataset Forge checks without a provider and keeps Nodes 2.0 actions in the panel", async ({ page }) => {
  // Keep the Manual button clear of the host's persistent version warning.
  await page.setViewportSize({ width: 1800, height: 1100 });
  await configureRenderer(page, true);
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeTemplates = page.getByRole("dialog").getByRole("button", { name: "Close dialog", exact: true });
  await page.addLocatorHandler(closeTemplates, async () => { await closeTemplates.click(); }, { times: 1 });
  try {
    const datasetId = await page.evaluate(() => {
      type Node = {
        id: number;
        pos: [number, number];
        connect(slot: number, target: Node, targetSlot: number): void;
      };
      const image = window.LiteGraph.createNode("EmptyImage") as Node;
      const forge = window.LiteGraph.createNode("FiLDatasetForge") as Node;
      image.pos = [80, 120];
      forge.pos = [430, 120];
      window.app.graph.add(image);
      window.app.graph.add(forge);
      image.connect(0, forge, 0);
      return forge.id;
    });

    const panel = page.locator(".fil-ds-root");
    const native = page.locator(`.lg-node[data-node-id="${datasetId}"]`);
    await expect(native).toBeVisible();
    await expect(native.locator('[data-widget-name="dont_caption"]')).toBeHidden();
    await expect(panel.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
    const [request] = await Promise.all([
      page.waitForRequest(request =>
        request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")),
      panel.getByRole("button", { name: "Check", exact: true }).click(),
    ]);
    const payload = request.postDataJSON();
    expect(payload.partial_execution_targets.map(String)).toEqual([String(datasetId)]);
    expect(payload.prompt[String(datasetId)].inputs.dry_run).toBe(true);
    await expect(panel.getByText("Check complete", { exact: true })).toBeVisible();
    await expect.poll(() => page.evaluate((id) => {
      const nodes = window.app.graph._nodes as Array<{ id: number; widgets: Array<{ name: string; value: unknown }> }>;
      return nodes.find(node => node.id === id)?.widgets.find(widget => widget.name === "dry_run")?.value;
    }, datasetId)).toBe(false);
    await expect(panel.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
    await panel.getByRole("button", { name: "Manual", exact: true }).click();
    await expect(panel.locator("textarea")).toBeVisible();
    await expect(native.locator('[data-widget-name="captions"] textarea')).toBeHidden();
  } finally {
    await closeScratchWorkflow(page);
  }
});
