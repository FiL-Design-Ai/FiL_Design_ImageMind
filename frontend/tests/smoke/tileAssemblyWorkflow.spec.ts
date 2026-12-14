import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, fillNumber, openBlankWorkflow } from "./comfyWindow";

test("Tile Assembly keeps its real tile/layout links and controls in ComfyUI workflow data", async ({ page }) => {
  await page.goto("/");
  await openBlankWorkflow(page);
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
        widgets: Array<{ name: string; value: unknown }>;
        _filTileAssemblyState?: { nodeState: Record<string, unknown> };
      };
      const make = (type: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(type) as Node | null;
        if (!node) throw new Error(`${type} is unavailable`);
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };

      const source = make("FiLUpscaleSimple", [-700, 40]);
      const featherSource = make("FiLUpscaleTileCalc", [-360, 40]);
      const assembly = make("FiLTileAssembly", [40, 40]);
      const link = (from: Node, output: string, to: Node, input: string) => {
        const outputSlot = from.outputs.findIndex((item) => item.name === output);
        const inputSlot = to.inputs.findIndex((item) => item.name === input);
        if (outputSlot < 0 || inputSlot < 0) throw new Error(`Missing ${output} -> ${input} socket`);
        from.connect(outputSlot, to, inputSlot);
        return { outputSlot, inputSlot };
      };

      const tilesLink = link(source, "tiles", assembly, "tiles");
      const layoutLink = link(source, "layout", assembly, "layout");
      return {
        sourceId: source.id,
        featherSourceId: featherSource.id,
        assemblyId: assembly.id,
        tilesLink,
        layoutLink,
      };
    });

    const panel = page.locator(".fil-tla-root");
    const feather = panel.getByRole("slider", { name: "Feather depth" });
    await expect(feather).toBeVisible();
    await fillNumber(panel.locator('input[type="text"][aria-label="Feather depth"]'), "1.25");

    const blend = panel.getByRole("combobox", { name: "Blend curve" });
    await blend.selectOption("Linear");
    await panel.getByRole("button", { name: /Off/ }).click();

    const featherLink = await page.evaluate(({ assemblyId, featherSourceId }) => {
      type Node = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        outputs: Array<{ name: string }>;
        connect(slot: number, target: unknown, targetSlot: number): unknown;
      };
      const nodes = window.app.graph._nodes as Node[];
      const assembly = nodes.find((node) => node.id === assemblyId);
      const source = nodes.find((node) => node.id === featherSourceId);
      if (!assembly || !source) throw new Error("Tile Assembly or its control source is missing");
      const outputSlot = source.outputs.findIndex((output) => output.name === "upscale_by");
      const inputSlot = assembly.inputs.findIndex((input) => input.name === "feather_strength");
      if (outputSlot < 0 || inputSlot < 0) throw new Error("Missing upscale_by -> feather_strength socket");
      source.connect(outputSlot, assembly, inputSlot);
      return { outputSlot, inputSlot };
    }, { assemblyId: ids.assemblyId, featherSourceId: ids.featherSourceId });
    await expect(feather).toBeDisabled();

    const savedGraph = await page.evaluate(() => window.app.graph.serialize?.());
    if (!savedGraph) throw new Error("ComfyUI graph serializer is unavailable");
    await page.evaluate(async (graph) => window.app.loadGraphData?.(graph), savedGraph);

    const restored = await page.evaluate(async ({ assemblyId, sourceId, featherSourceId }) => {
      type NodeLike = {
        id: number;
        inputs: Array<{ name: string; link: number | null }>;
        widgets: Array<{ name: string; value: unknown }>;
        _filTileAssemblyState?: { nodeState: Record<string, unknown> };
      };
      const app = window.app as unknown as {
        graph: { _nodes: unknown[] };
        graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
      };
      const node = app.graph._nodes.find((item) => (item as NodeLike).id === assemblyId) as NodeLike | undefined;
      if (!node) throw new Error("Tile Assembly did not return after workflow reload");
      const prompt = await app.graphToPrompt();
      return {
        inputs: prompt.output[String(assemblyId)]?.inputs,
        sourceId: String(sourceId),
        featherSourceId: String(featherSourceId),
        links: Object.fromEntries(node.inputs.map((input) => [input.name, input.link])),
        state: node._filTileAssemblyState?.nodeState,
        widgets: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
      };
    }, { assemblyId: ids.assemblyId, sourceId: ids.sourceId, featherSourceId: ids.featherSourceId });

    expect(restored.inputs?.tiles).toEqual([restored.sourceId, ids.tilesLink.outputSlot]);
    expect(restored.inputs?.layout).toEqual([restored.sourceId, ids.layoutLink.outputSlot]);
    expect(restored.inputs?.feather_strength).toEqual([restored.featherSourceId, featherLink.outputSlot]);
    expect(restored.links.tiles).not.toBeNull();
    expect(restored.links.layout).not.toBeNull();
    expect(restored.links.feather_strength).not.toBeNull();
    expect(restored.state).toMatchObject({ blend_mode: "Linear", feather_strength: 1.25, color_match: "None" });
    expect(restored.widgets).toMatchObject({ blend_mode: "Linear", feather_strength: 1.25, color_match: "None" });
    await expect(feather).toBeDisabled();
    await expect(blend).toHaveValue("Linear");
    expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
  } finally {
    await closeScratchWorkflow(page);
  }
});
