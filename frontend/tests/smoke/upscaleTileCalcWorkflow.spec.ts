import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, nodePanel, openBlankWorkflow } from "./comfyWindow";

for (const kind of ["FiLUpscaleSimple", "FiLUpscaleTileCalc"]) {
  test(`${kind} restores all ten widget links and exports their values`, async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);
    try {
      const result = await page.evaluate(async (kind) => {
        type Node = {
          id: number;
          pos: [number, number];
          inputs: Array<{ name: string; link: number | null }>;
          widgets: Array<{ value: unknown }>;
          connect(slot: number, target: Node, input: number): unknown;
        };
        const make = (type: string, pos: [number, number]) => {
          const node = window.LiteGraph.createNode(type) as Node;
          node.pos = pos;
          window.app.graph.add(node);
          return node;
        };
        const target = make(kind, [120, 80]);
        const values = {
          upscale_factor: 1.5, tile_size: 512, tile_overlap: 96, auto_overlap: true,
          auto_mode: true, auto_profile: "High VRAM", manual_tile_cols: 2, manual_tile_rows: 3,
          non_square_tiles: true, auto_fix_thin_edges: true,
        };
        for (const [index, [name, value]] of Object.entries(values).entries()) {
          const source = make("PrimitiveNode", [-280, 60 + index * 80]);
          const slot = target.inputs.findIndex(input => input.name === name);
          if (slot < 0) throw new Error(`Missing socket ${name}`);
          source.connect(0, target, slot);
          if (target.inputs[slot].link == null) throw new Error(`Connection refused: ${name}`);
          source.widgets[0].value = value;
        }
        const graph = JSON.parse(JSON.stringify(window.app.graph.serialize?.()));
        await window.app.loadGraphData?.(graph);
        const app = window.app as unknown as {
          graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
        };
        return { inputs: (await app.graphToPrompt()).output[String(target.id)].inputs, values };
      }, kind);
      expect(result.inputs).toMatchObject(result.values);
      const panel = page.locator(".fil-up-root");
      await expect(panel.locator("select:disabled")).toHaveCount(1);
      await expect(panel.locator('[role="switch"]:disabled')).toHaveCount(3);
      await expect(panel.locator("input.fil-w-num:disabled")).toHaveCount(5);
    } finally {
      await closeScratchWorkflow(page);
    }
  });
}

test("Upscaler Advanced keeps widget values and graph-driven controls in real ComfyUI workflow data", async ({ page }) => {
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
      const make = (pos: [number, number]) => {
        const node = window.LiteGraph.createNode("FiLUpscaleTileCalc") as Node | null;
        if (!node) throw new Error("Upscaler Advanced is unavailable");
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };

      // Keep the interactive target left of ComfyUI's bottom-right minimap.
      // The source can sit off-canvas; it only supplies the graph link.
      const source = make([-400, 40]);
      const target = make([40, 40]);
      const outputSlot = source.outputs.findIndex((output) => output.name === "upscale_by");
      const inputSlot = target.inputs.findIndex((input) => input.name === "upscale_factor");
      if (outputSlot < 0 || inputSlot < 0) throw new Error("Upscaler Advanced widget socket is missing");
      source.connect(outputSlot, target, inputSlot);
      return {
        sourceId: source.id,
        targetId: target.id,
        outputSlot,
        linkId: target.inputs[inputSlot]?.link ?? null,
      };
    });
    expect(nodeIds.linkId, "the test graph must contain a real ComfyUI link").not.toBeNull();

    let targetPanel = await nodePanel(page, nodeIds.targetId, ".fil-up-root");
    const factorInput = () => targetPanel.getByRole("slider", { name: "🔍 Upscale factor" });
    await expect(factorInput()).toBeVisible();
    await expect(factorInput()).toBeDisabled();

    const overlapInput = targetPanel.locator(".fil-up-field").filter({ hasText: "🧵 Overlap" }).getByRole("textbox");
    await overlapInput.fill("96");
    await overlapInput.press("Enter");
    await targetPanel.getByRole("button", { name: /VRAM Profile/ }).click();
    await targetPanel.locator("select").selectOption({ label: "👑 Ultra Quality (1536px)" });

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);
    targetPanel = await nodePanel(page, nodeIds.targetId, ".fil-up-root");
    await expect(factorInput()).toBeDisabled();
    await expect(targetPanel.locator("select")).toHaveValue("Ultra Quality");

    const restored = await page.evaluate(async ({ targetId, sourceId }) => {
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
      const node = app.graph._nodes.find((item) => (item as NodeLike).id === targetId) as NodeLike | undefined;
      if (!node) throw new Error("Upscaler Advanced did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(targetId)]?.inputs,
        sourceId: String(sourceId),
        outputSlot: node.inputs.find((input) => input.name === "upscale_factor")?.link,
        state: node._filUpscaleState?.nodeState,
        tileOverlap: node.widgets.find((widget) => widget.name === "tile_overlap")?.value,
        autoMode: node.widgets.find((widget) => widget.name === "auto_mode")?.value,
        autoProfile: node.widgets.find((widget) => widget.name === "auto_profile")?.value,
      };
    }, { targetId: nodeIds.targetId, sourceId: nodeIds.sourceId });

    expect(restored.inputs?.upscale_factor).toEqual([restored.sourceId, nodeIds.outputSlot]);
    expect(restored.outputSlot).not.toBeNull();
    expect(restored.inputs).toMatchObject({
      tile_overlap: 96,
      auto_mode: true,
      auto_profile: "Ultra Quality",
    });
    expect(restored.state).toMatchObject({
      tile_overlap: 96,
      auto_mode: true,
      auto_profile: "Ultra Quality",
    });
    expect(restored.tileOverlap).toBe(96);
    expect(restored.autoMode).toBe(true);
    expect(restored.autoProfile).toBe("Ultra Quality");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
