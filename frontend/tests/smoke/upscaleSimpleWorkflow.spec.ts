import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, nodePanel, openBlankWorkflow } from "./comfyWindow";

test("Upscaler Simple keeps its optional-model controls and graph-driven value in real ComfyUI workflow data", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
  const promptRequests: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/prompt")) {
      promptRequests.push(request.url());
    }
  });

  try {
    const nodeIds = await page.evaluate(() => {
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

      const source = make("FiLUpscaleTileCalc", [-400, 40]);
      const simple = make("FiLUpscaleSimple", [40, 40]);
      const outputSlot = source.outputs.findIndex((output) => output.name === "upscale_by");
      const inputSlot = simple.inputs.findIndex((input) => input.name === "upscale_factor");
      if (outputSlot < 0 || inputSlot < 0) throw new Error("Upscaler Simple widget socket is missing");
      source.connect(outputSlot, simple, inputSlot);
      return {
        sourceId: source.id,
        simpleId: simple.id,
        outputSlot,
        linkId: simple.inputs[inputSlot]?.link ?? null,
        outputs: simple.outputs.map((output) => output.name),
      };
    });
    expect(nodeIds.linkId, "the test graph must contain a real ComfyUI link").not.toBeNull();
    expect(nodeIds.outputs).toEqual(["image", "tiles", "latent", "latent_tiles", "layout"]);

    let simplePanel = await nodePanel(page, nodeIds.simpleId, ".fil-up-root");
    const factorInput = () => simplePanel.getByRole("slider", { name: "🔍 Upscale factor" });
    await expect(factorInput()).toBeVisible();
    await expect(factorInput()).toBeDisabled();

    const overlapInput = simplePanel.locator(".fil-up-field").filter({ hasText: "🧵 Overlap" }).getByRole("textbox");
    await overlapInput.fill("96");
    await overlapInput.press("Enter");
    await simplePanel.getByRole("button", { name: /VRAM Profile/ }).click();
    await simplePanel.locator("select").selectOption({ label: "👑 Ultra Quality (1536px)" });

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);
    simplePanel = await nodePanel(page, nodeIds.simpleId, ".fil-up-root");
    await expect(factorInput()).toBeDisabled();
    await expect(simplePanel.locator("select")).toHaveValue("Ultra Quality");

    const restored = await page.evaluate(async ({ simpleId, sourceId }) => {
      type NodeLike = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
        _filUpscaleState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as NodeLike).id === simpleId) as NodeLike | undefined;
      if (!node) throw new Error("Upscaler Simple did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(simpleId)]?.inputs,
        sourceId: String(sourceId),
        linkedInput: node.inputs.find((input) => input.name === "upscale_factor")?.link,
        state: node._filUpscaleState?.nodeState,
        tileOverlap: node.widgets.find((widget) => widget.name === "tile_overlap")?.value,
        autoMode: node.widgets.find((widget) => widget.name === "auto_mode")?.value,
        autoProfile: node.widgets.find((widget) => widget.name === "auto_profile")?.value,
      };
    }, { simpleId: nodeIds.simpleId, sourceId: nodeIds.sourceId });

    expect(restored.inputs?.upscale_factor).toEqual([restored.sourceId, nodeIds.outputSlot]);
    expect(restored.linkedInput).not.toBeNull();
    expect(restored.inputs).toMatchObject({ tile_overlap: 96, auto_mode: true, auto_profile: "Ultra Quality" });
    expect(restored.state).toMatchObject({ tile_overlap: 96, auto_mode: true, auto_profile: "Ultra Quality" });
    expect(restored.tileOverlap).toBe(96);
    expect(restored.autoMode).toBe(true);
    expect(restored.autoProfile).toBe("Ultra Quality");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
