import { expect, test, type Page } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

type Job = {
  status: { completed: boolean; messages: unknown[] };
  prompt: [unknown, string, Record<string, { inputs: Record<string, unknown> }>, unknown, string[]];
  outputs: Record<string, object>;
};

async function submit(page: Page, action: () => Promise<unknown>): Promise<Job> {
  const [response] = await Promise.all([
    page.waitForResponse((response) =>
      new URL(response.url()).pathname.endsWith("/prompt") && response.request().method() === "POST"),
    action(),
  ]);
  expect(response.ok(), await response.text()).toBe(true);
  const { prompt_id: id } = await response.json() as { prompt_id: string };
  let job: Job | undefined;
  await expect.poll(async () => {
    const history = await page.request.get(`/history/${id}`);
    job = (await history.json() as Record<string, Job>)[id];
    return Boolean(job?.status);
  }).toBe(true);
  expect(job?.status.completed, JSON.stringify(job?.status.messages)).toBe(true);
  return job!;
}

for (const vue of [false, true]) {
  test(`pauses and resumes both streams in ${vue ? "Nodes 2.0" : "LiteGraph"}`, async ({ page }, testInfo) => {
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
    const closeGallery = page.getByRole("dialog").getByRole("button", { name: "Close dialog", exact: true });
    await page.addLocatorHandler(closeGallery, async () => { await closeGallery.click(); }, { times: 1 });
    try {
      const { ids, freshInputs } = await page.evaluate(() => {
        type Node = {
          id: string | number;
          pos: [number, number];
          inputs: { name: string }[];
          widgets: { name: string; value: unknown }[];
          connect(output: number, target: Node, input: number): void;
        };
        const make = (name: string, pos: [number, number]) => {
          const node = window.LiteGraph.createNode(name) as Node;
          if (!node) throw new Error(`Node unavailable: ${name}`);
          node.pos = pos;
          window.app.graph.add(node);
          return node;
        };
        const image = make("EmptyImage", [60, 105]);
        const latent = make("EmptyLatentImage", [60, 315]);
        for (const source of [image, latent]) {
          source.widgets.find((widget) => widget.name === "width")!.value = 128;
          source.widgets.find((widget) => widget.name === "height")!.value = 96;
          source.widgets.find((widget) => widget.name === "batch_size")!.value = 2;
        }
        image.widgets.find((widget) => widget.name === "color")!.value = 0x467caa;
        const gate = make("FiLPause", [360, 110]);
        const preview = make("PreviewImage", [770, 110]);
        const save = make("SaveLatent", [770, 400]);
        const independent = make("PreviewImage", [60, 525]);
        image.connect(0, gate, gate.inputs.findIndex((slot) => slot.name === "image"));
        latent.connect(0, gate, gate.inputs.findIndex((slot) => slot.name === "latent"));
        gate.connect(0, preview, 0);
        gate.connect(1, save, 0);
        image.connect(0, independent, 0);
        window.app.canvas?.centerOnNode?.(gate);
        window.app.canvas?.setDirty?.(true, true);
        return {
          ids: Object.fromEntries(Object.entries({ gate, image, latent, preview, save, independent })
            .map(([key, node]) => [key, String(node.id)])),
          freshInputs: gate.inputs.map((slot) => slot.name),
        };
      });
      expect(freshInputs).toEqual(["image", "latent"]);
      await expect.poll(() => page.evaluate((id) => {
        const nodes = window.app.graph._nodes as { id: string | number; size: [number, number] }[];
        return nodes.find((node) => String(node.id) === id)?.size[1] ?? Infinity;
      }, ids.gate)).toBeLessThan(260);

      const restored = await page.evaluate(async (ids) => {
        type Link = [number, number, number, number, number, string];
        type Input = { name: string; type: string; link: number | null; widget?: { name: string } };
        type Workflow = {
          last_link_id: number;
          nodes: { id: number; inputs: Input[]; outputs: { links: number[] }[] }[];
          links: Link[];
        };
        const app = window.app;
        const legacy = app.graph.serialize?.() as Workflow;
        const gate = legacy.nodes.find((node) => String(node.id) === ids.gate)!;
        const image = legacy.nodes.find((node) => String(node.id) === ids.image)!;
        const strayLink = ++legacy.last_link_id;
        for (const link of legacy.links) {
          if (link[3] === gate.id) link[4]++;
        }
        gate.inputs.unshift({ name: "mode", type: "COMBO", link: strayLink, widget: { name: "mode" } });
        image.outputs[0].links.push(strayLink);
        legacy.links.push([strayLink, image.id, 0, gate.id, 0, "COMBO"]);
        await app.loadGraphData?.(legacy);
        const graph = app.graph.serialize?.() as Workflow;
        return {
          inputs: graph.nodes.find((node) => node.id === gate.id)!.inputs.map((slot) => slot.name),
          links: graph.links.filter((link) => link[3] === gate.id).map((link) => [String(link[1]), link[4]]),
        };
      }, ids);
      expect(restored.inputs).toEqual(["image", "latent"]);
      expect(restored.links).toEqual(expect.arrayContaining([[ids.image, 0], [ids.latent, 1]]));
      expect(restored.links).toHaveLength(2);

      const panel = page.locator(".fil-pause");
      const run = () => page.evaluate(() => (window.app as unknown as {
        queuePrompt(number: number, count: number): Promise<unknown>;
      }).queuePrompt(0, 1));
      await expect(panel).toBeVisible();
      await expect(panel.getByRole("button", { name: /Continue/ })).toBeDisabled();
      const paused = await submit(page, run);
      expect(paused.outputs).toHaveProperty(ids.gate);
      expect(paused.outputs).toHaveProperty(ids.independent);
      expect(paused.outputs).not.toHaveProperty(ids.preview);
      expect(paused.prompt[4]).not.toContain(ids.save);

      await expect(panel.getByRole("status")).toContainText("ready to continue");
      await expect(panel.locator("img")).toBeVisible();
      await panel.getByRole("button", { name: "Next image" }).click();
      await expect(panel.locator(".fil-pause-batch")).toContainText("2 / 2");
      const box = (await panel.boundingBox())!;
      await page.screenshot({
        path: testInfo.outputPath("pause.png"),
        clip: { x: box.x - 12, y: box.y - 78, width: box.width + 24, height: box.height + 96 },
      });

      const [saved] = await Promise.all([
        page.waitForResponse((response) =>
          new URL(response.url()).pathname.endsWith("/upload/image") && response.request().method() === "POST"),
        panel.getByRole("button", { name: "Save to ComfyUI/output" }).click(),
      ]);
      expect(saved.ok()).toBe(true);
      await expect(panel.getByRole("status")).toContainText("output/Pause_");

      const [download] = await Promise.all([
        page.waitForEvent("download"),
        panel.getByRole("button", { name: "Download PNG" }).click(),
      ]);
      expect(download.suggestedFilename()).toBe("Pause.png");

      const [opened] = await Promise.all([
        page.waitForEvent("popup"),
        panel.getByRole("link", { name: "Open", exact: true }).click(),
      ]);
      await opened.waitForLoadState();
      expect(opened.url()).toContain("/view?");
      await opened.close();

      await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
      await panel.getByRole("button", { name: "Copy", exact: true }).click();
      await expect(panel.getByRole("status")).toContainText("Image copied");

      const token = (paused.outputs[ids.gate] as { fil_pause: { token: string }[] }).fil_pause[0].token;
      const serialized = await page.evaluate(() => JSON.stringify(window.app.graph.serialize?.()));
      expect(serialized).not.toContain(token);

      const currentTab = (await page.getByRole("tab", { selected: true }).innerText()).trim();
      await openBlankWorkflow(page);
      await page.getByRole("tab", { name: currentTab, exact: true }).click();
      await expect(panel.getByRole("status")).toContainText("ready to continue");

      const resumed = await submit(page, () => panel.getByRole("button", { name: /Continue/ }).click());
      expect(resumed.outputs[ids.preview]).toMatchObject({ images: [expect.anything(), expect.anything()] });
      expect(resumed.prompt[4]).toEqual(expect.arrayContaining([ids.save, ids.preview]));
      expect(resumed.prompt[4]).not.toContain(ids.independent);
      expect(resumed.prompt[2][ids.gate].inputs).not.toHaveProperty("image");
      expect(resumed.prompt[2][ids.gate].inputs).not.toHaveProperty("latent");
      await expect(panel.getByRole("status")).toContainText("Continued");

      const regenerated = await submit(page, () => panel.getByRole("button", { name: /Regenerate/ }).click());
      expect(regenerated.prompt[4]).toEqual([ids.gate]);
      await expect(panel.getByRole("status")).toContainText("ready to continue");

      const pauseSwitch = panel.getByRole("switch", { name: "Pause on Run" });
      await expect(pauseSwitch).toHaveAttribute("aria-checked", "true");
      await pauseSwitch.click();
      const passed = await submit(page, run);
      expect(passed.outputs).toHaveProperty(ids.preview);
      expect(passed.prompt[4]).toContain(ids.save);
      await expect(panel.getByRole("status")).toContainText("runs through");
      await page.evaluate(async () => {
        await window.app.loadGraphData?.(window.app.graph.serialize?.());
      });
      await expect(pauseSwitch).toHaveAttribute("aria-checked", "false");
    } finally {
      await closeScratchWorkflow(page).catch(() => {});
    }
  });
}
