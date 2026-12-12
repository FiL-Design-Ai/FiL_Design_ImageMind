import { expect, test } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

for (const vue of [false, true]) {
  test(`Cinema Rig preserves settings and connections in ${vue ? "Nodes 2.0" : "LiteGraph"}`, async ({ page }) => {
    await page.route("**/settings", async (route) => {
      if (route.request().method() !== "GET") return route.continue();
      const response = await route.fetch();
      await route.fulfill({ response, json: {
        ...await response.json(),
        "Comfy.VueNodes.Enabled": vue,
        "Comfy.Locale": "en",
        "FiL_Design_ImageMind.Language": "English",
      } });
    });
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
      const rigId = await page.evaluate(() => {
        const node = window.LiteGraph.createNode("FiLCinemaRig") as { id: number; pos: [number, number] } | null;
        if (!node) throw new Error("FiLCinemaRig is unavailable");
        node.pos = [180, 90];
        window.app.graph.add(node);
        return node.id;
      });

      const panel = page.locator(".fil-cnr-root");
      await panel.getByRole("button", { name: "Edit image" }).click({ timeout: 15_000 });
      await expect(panel.locator("textarea")).toHaveCount(0);
      await expect(panel.getByText("Editing instructions")).toBeVisible();
      await panel.getByRole("combobox", { name: "Look" }).selectOption("Christopher Nolan (IMAX 70mm)");
      await panel.getByRole("button", { name: /Framing & light/ }).click();
      await expect(panel.getByRole("combobox", { name: "Framing" })).toBeVisible();
      await panel.getByRole("button", { name: /Framing & light/ }).click();
      await panel.getByRole("button", { name: /Camera & lens/ }).click();
      const camera = panel.getByRole("combobox", { name: "Camera", exact: true });
      await expect(camera.locator("option:checked")).toHaveText("Style only");
      await camera.selectOption("Sony Venice 2");
      await panel.getByRole("button", { name: /Camera & lens/ }).click();
      await expect(panel.getByRole("button", { name: /Camera & lens/ })).toHaveText(/Custom values/);
      await panel.getByRole("button", { name: /Camera & lens/ }).click();
      await panel.getByRole("button", { name: "Manual" }).click();
      await expect(camera).toHaveValue("Sony Venice 2");
      await panel.getByRole("button", { name: /Camera & lens/ }).click();
      await panel.getByRole("button", { name: "New shot" }).click();
      await expect(panel.locator("textarea")).toBeEnabled();
      await panel.locator("textarea").fill("A boxer in a smoky gym");

      await panel.getByRole("button", { name: /Color & output/ }).click();
      await panel.getByRole("button", { name: "LLM rewrite" }).click();
      await expect(panel.getByRole("status")).toContainText("Connect Provider Loader");
      await page.evaluate((id) => {
        type Node = {
          id: number;
          pos: [number, number];
          inputs: Array<{ name: string }>;
          connect(slot: number, target: Node, inputSlot: number): void;
        };
        const rig = (window.app.graph._nodes as Node[]).find((node) => node.id === id);
        const provider = window.LiteGraph.createNode("FiLProviderLoader") as Node | null;
        if (!rig || !provider) throw new Error("Cinema Rig or Provider Loader is unavailable");
        provider.pos = [570, 90];
        window.app.graph.add(provider);
        provider.connect(0, rig, rig.inputs.findIndex((input) => input.name === "config"));
      }, rigId);
      await expect(panel.getByRole("status")).toContainText("Provider connected");

      const graph = await page.evaluate(() => window.app.graph.serialize?.());
      if (!graph) throw new Error("ComfyUI graph serializer is unavailable");
      await page.evaluate(async (saved) => window.app.loadGraphData?.(saved), graph);

      const restored = await page.evaluate(async (id) => {
        type Node = { id: number; widgets: Array<{ name: string; value: unknown }> };
        const app = window.app as unknown as {
          graph: { _nodes: unknown[] };
          graphToPrompt: () => Promise<{ output: Record<string, { inputs: Record<string, unknown> }> }>;
        };
        const node = app.graph._nodes.find((item) => (item as Node).id === id) as Node | undefined;
        if (!node) throw new Error("Cinema Rig did not return after workflow reload");
        const prompt = await app.graphToPrompt();
        return {
          inputs: prompt.output[String(id)]?.inputs,
          widgets: Object.fromEntries(node.widgets.map((widget) => [widget.name, widget.value])),
        };
      }, rigId);

      expect(restored.inputs).toMatchObject({
        scene_prompt: "A boxer in a smoky gym",
        mode: "Original Shot",
        setup_mode: "Custom Hardware",
        camera: "Sony Venice 2",
        polish_mode: "LLM Polish (Gen-Rig)",
      });
      expect(restored.widgets).toMatchObject({ camera: "Sony Venice 2", mode: "Original Shot" });
      await page.evaluate((id) => {
        type Node = {
          id: number;
          pos: [number, number];
          inputs: Array<{ name: string }>;
          connect(slot: number, target: Node, inputSlot: number): void;
        };
        const rig = (window.app.graph._nodes as Node[]).find((node) => node.id === id);
        const text = window.LiteGraph.createNode("PrimitiveStringMultiline") as Node | null;
        if (!rig || !text) throw new Error("Cinema Rig or text node is unavailable");
        text.pos = [-100, 90];
        window.app.graph.add(text);
        text.connect(0, rig, rig.inputs.findIndex((input) => input.name === "scene_prompt"));
      }, rigId);
      await expect(panel.locator("textarea")).toHaveJSProperty("readOnly", true);
      await panel.getByRole("button", { name: "Edit image" }).click();
      await expect(panel.locator("textarea")).toHaveCount(0);
      await panel.getByRole("button", { name: "New shot" }).click();
      await expect(panel.locator("textarea")).toHaveJSProperty("readOnly", true);
      expect(promptRequests, "the smoke must not submit a real prompt").toEqual([]);
    } finally {
      await closeScratchWorkflow(page);
    }
  });
}
