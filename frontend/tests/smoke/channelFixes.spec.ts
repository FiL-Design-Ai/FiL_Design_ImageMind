import { writeFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { closeScratchWorkflow, openBlankWorkflow } from "./comfyWindow";

type Slot = { name: string; label?: string; link?: number | null };
type Node = {
  id: number | string; pos: [number, number]; title: string; inputs: Slot[];
  widgets: { name: string; value: unknown }[];
  properties: { fil_wireless?: { subs: Record<string, string>; sources?: Record<string, string | null> }; fil_channel_names?: Record<string, string> };
  connect(output: number, target: Node, input: number): void;
};
type Workflow = {
  nodes: Node[];
  links: Array<unknown[] | { id: number; target_id: number }>;
  definitions?: { subgraphs: Workflow[] };
};
type Prompt = Record<string, { class_type: string; inputs: Record<string, unknown> }>;
type Graph = { _nodes: Node[]; add(node: Node): void; remove(node: Node): void; serialize(): Workflow;
  convertToSubgraph(items: Set<Node>): { node: Node; subgraph: Graph } };
type App = {
  graph: Graph;
  graphToPrompt(): Promise<{ workflow: Workflow; output: Prompt }>;
  queuePrompt(number: number, count: number): Promise<unknown>;
  handleFile(file: File): Promise<void>;
};
type Image = { filename: string; type: string; subfolder: string };
type Job = { status: { completed: boolean }; outputs: Record<string, { images?: Image[]; text?: string[] }> };

async function open(page: Page, vue: boolean): Promise<void> {
  await page.route("**/settings", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    await route.fulfill({ response, json: {
      ...await response.json(), "Comfy.VueNodes.Enabled": vue,
      "Comfy.Locale": "en", "FiL_Design_ImageMind.Language": "English",
      "FiL_Design_ImageMind.Wireless.Enabled": true,
    } });
  });
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeGallery = page.getByRole("dialog").getByRole("button", { name: "Close dialog", exact: true });
  await page.addLocatorHandler(closeGallery, async () => { await closeGallery.click(); }, { times: 1 });
}

async function queue(page: Page) {
  const [response] = await Promise.all([
    page.waitForResponse((response) =>
      new URL(response.url()).pathname.endsWith("/prompt") && response.request().method() === "POST"),
    page.evaluate(() => (window.app as unknown as App).queuePrompt(0, 1)),
  ]);
  const body = await response.json() as { prompt_id?: string; error?: { type: string } };
  const sent = response.request().postDataJSON() as { prompt: Prompt; extra_data: { extra_pnginfo: { workflow: Workflow } } };
  return { status: response.status(), body, sent };
}

async function history(page: Page, id: string | undefined): Promise<Job> {
  if (!id) throw new Error("ComfyUI did not return a prompt id");
  const promptId = id;
  let job: Job | undefined;
  await expect.poll(async () => {
    job = (await (await page.request.get(`/history/${promptId}`)).json() as Record<string, Job>)[promptId];
    return job?.status.completed;
  }).toBe(true);
  return job!;
}

async function readPng(page: Page, job: Job, id: number | string, outputPath: string) {
  const image = job.outputs[id].images![0];
  const query = new URLSearchParams(image);
  const response = await page.request.get(`/view?${query}`);
  expect(response.ok()).toBe(true);
  const png = await response.body();
  writeFileSync(outputPath, png);
  const encoded = png.toString("base64");
  const pixel = await page.evaluate(async (data) => {
    const bitmap = await createImageBitmap(await (await fetch(`data:image/png;base64,${data}`)).blob());
    const canvas = new OffscreenCanvas(1, 1);
    const context = canvas.getContext("2d")!;
    context.drawImage(bitmap, 0, 0, 1, 1);
    return [...context.getImageData(0, 0, 1, 1).data];
  }, encoded);
  let workflow: Workflow | undefined;
  for (let offset = 8; offset + 12 <= png.length;) {
    const length = png.readUInt32BE(offset);
    if (png.toString("ascii", offset + 4, offset + 8) === "tEXt") {
      const field = png.toString("utf8", offset + 8, offset + 8 + length);
      if (field.startsWith("workflow\0")) workflow = JSON.parse(field.slice("workflow\0".length)) as Workflow;
    }
    offset += length + 12;
  }
  expect(workflow).toBeDefined();
  return { workflow: workflow!, pixel, encoded };
}

for (const vue of [false, true]) {
  test(`Channel keeps sources and clean PNG metadata in ${vue ? "a Nodes 2.0 subgraph" : "LiteGraph"}`, async ({ page }, testInfo) => {
    await open(page, vue);
    try {
      const { ids, scope, snapshot } = await page.evaluate(async (subgraph) => {
        const app = window.app as unknown as App;
        const make = (name: string, title: string, pos: [number, number]) => {
          const node = window.LiteGraph.createNode(name) as Node;
          node.pos = pos;
          node.title = title;
          app.graph.add(node);
          return node;
        };
        const red = make("EmptyImage", "Red source", [65, 75]);
        const blue = make("EmptyImage", "Blue source", [65, 330]);
        const green = make("EmptyImage", "Green source", [65, 580]);
        for (const [node, color] of [[red, 0xff0000], [blue, 0xff], [green, 0xff00]] as const) {
          for (const [name, value] of Object.entries({ width: 64, height: 64, color })) {
            node.widgets.find((widget) => widget.name === name)!.value = value;
          }
        }
        const redChannel = make("FiLChannel", "Red Channel", [490, 75]);
        const blueChannel = make("FiLChannel", "Blue Channel", [490, 340]);
        const redSave = make("SaveImage", "Red result", [900, 75]);
        const blueSave = make("SaveImage", "Blue result", [900, 350]);
        const greenSave = make("SaveImage", "Physical control", [900, 620]);
        const run = crypto.randomUUID();
        for (const [index, node] of [redSave, blueSave, greenSave].entries()) {
          node.widgets.find((widget) => widget.name === "filename_prefix")!.value = `channel-${run}-${index}`;
        }
        for (const [source, channel] of [[red, redChannel], [blue, blueChannel]]) {
          const index = channel.inputs.findIndex((slot) => slot.name === "value.value0");
          if (index < 0) throw new Error("Missing first Channel data slot");
          channel.inputs[index].label = "PHOTO";
          channel.properties.fil_channel_names = { [channel.inputs[index].name]: "PHOTO" };
          source.connect(0, channel, index);
        }
        green.connect(0, greenSave, 0);
        const converted = subgraph
          ? app.graph.convertToSubgraph(new Set([red, blue, redChannel, blueChannel, redSave, blueSave]))
          : null;
        const scope = converted ? `${converted.node.id}:` : "";
        const local = converted?.subgraph ?? app.graph;
        const find = (title: string) => local._nodes.find((node) => node.title === title)!;
        const localRedSave = find("Red result");
        const localBlueSave = find("Blue result");
        localRedSave.properties.fil_wireless = { subs: { images: "PHOTO" } };
        localBlueSave.properties.fil_wireless = { subs: { images: "PHOTO 2" } };
        const snapshot = app.graph.serialize();
        await window.app.loadGraphData!(snapshot);
        return { scope, snapshot, ids: {
          redSave: localRedSave.id, blueSave: localBlueSave.id, greenSave: greenSave.id,
          red: find("Red source").id, blue: find("Blue source").id, redChannel: find("Red Channel").id,
        } };
      }, vue);
      const localGraph = (workflow: Workflow) => vue ? workflow.definitions!.subgraphs[0] : workflow;
      const sortedLinks = (workflow: Workflow) => [...localGraph(workflow).links].sort((a, b) =>
        Number(Array.isArray(a) ? a[0] : a.id) - Number(Array.isArray(b) ? b[0] : b.id));
      const cleanLinks = sortedLinks(snapshot);
      const saved = await queue(page);
      expect(saved.status, JSON.stringify(saved.body)).toBe(200);
      expect(saved.sent.prompt[`${scope}${ids.redSave}`].inputs.images).toEqual([`${scope}${ids.red}`, 0]);
      const firstJob = await history(page, saved.body.prompt_id);
      const redPng = await readPng(page, firstJob, `${scope}${ids.redSave}`, testInfo.outputPath("red.png"));
      expect(redPng.pixel).toEqual([255, 0, 0, 255]);
      expect(sortedLinks(saved.sent.extra_data.extra_pnginfo.workflow)).toEqual(cleanLinks);
      expect(sortedLinks(redPng.workflow)).toEqual(cleanLinks);
      const pngReceiver = localGraph(redPng.workflow).nodes.find((node) => String(node.id) === String(ids.redSave))!;
      expect(pngReceiver.inputs.find((input) => input.name === "images")).toMatchObject({ link: null });
      expect(pngReceiver.properties.fil_wireless?.sources?.images).toEqual(expect.any(String));

      // Open the saved file using ComfyUI's PNG importer, then submit it again.
      const reopened = await page.evaluate(async ({ encoded, id, scoped }) => {
        const app = window.app as unknown as App;
        const bytes = Uint8Array.from(atob(encoded), (byte) => byte.charCodeAt(0));
        await app.handleFile(new File([bytes], "channel-roundtrip.png", { type: "image/png" }));
        const graph = app.graph as Graph & { subgraphs: Map<string, Graph> };
        const local = scoped ? [...graph.subgraphs.values()][0] : graph;
        const receiver = local._nodes.find((node) => String(node.id) === String(id))!;
        return receiver.inputs.find((input) => input.name === "images")!.link ?? null;
      }, { encoded: redPng.encoded, id: ids.redSave, scoped: vue });
      expect(reopened).toBe(null);
      const roundTrip = await queue(page);
      expect(roundTrip.status, JSON.stringify(roundTrip.body)).toBe(200);
      const reopenedPng = await readPng(page, await history(page, roundTrip.body.prompt_id), `${scope}${ids.redSave}`, testInfo.outputPath("reopened-red.png"));
      expect(reopenedPng.pixel).toEqual([255, 0, 0, 255]);

      // Headless compilation starts from the same workflow with no wireless API links.
      const native = await page.evaluate(() => (window.app as unknown as App).graphToPrompt());
      expect(native.output[`${scope}${ids.redSave}`].inputs.images).toBeUndefined();
      const resolved = await page.request.post("/fil_design_imagemind/workflows/resolve_wireless", {
        data: { prompt: native.output, workflow: native.workflow },
      });
      expect(resolved.ok(), await resolved.text()).toBe(true);
      const headlessPrompt = (await resolved.json() as { prompt: Prompt }).prompt;
      expect(headlessPrompt[`${scope}${ids.redSave}`].inputs.images).toEqual([`${scope}${ids.red}`, 0]);
      expect(headlessPrompt[String(ids.greenSave)].inputs.images).toEqual(native.output[String(ids.greenSave)].inputs.images);
      const headlessJob = await page.request.post("/prompt", {
        data: { prompt: headlessPrompt, extra_data: { extra_pnginfo: { workflow: native.workflow } } },
      });
      expect(headlessJob.ok(), await headlessJob.text()).toBe(true);
      const headless = await readPng(page, await history(page, (await headlessJob.json()).prompt_id),
        `${scope}${ids.redSave}`, testInfo.outputPath("headless-red.png"));
      expect(headless.pixel).toEqual([255, 0, 0, 255]);

      await page.evaluate(({ id, scoped }) => {
        const graph = (window.app as unknown as App).graph as Graph & { subgraphs: Map<string, Graph> };
        const local = scoped ? [...graph.subgraphs.values()][0] : graph;
        local.remove(local._nodes.find((node) => String(node.id) === String(id))!);
      }, { id: ids.redChannel, scoped: vue });
      const deleted = await queue(page);
      expect(deleted.status, JSON.stringify(deleted.body)).toBe(200);
      expect(deleted.sent.prompt[`${scope}${ids.redSave}`].inputs.images).toBeUndefined();
      expect(deleted.sent.prompt[`${scope}${ids.blueSave}`].inputs.images).toEqual([`${scope}${ids.blue}`, 0]);
      const jobAfterRemoval = await history(page, deleted.body.prompt_id);
      expect(jobAfterRemoval.outputs[`${scope}${ids.redSave}`]).toBeUndefined();
      const bluePng = await readPng(page, jobAfterRemoval, `${scope}${ids.blueSave}`, testInfo.outputPath("blue-after-removal.png"));
      expect(bluePng.pixel).toEqual([0, 0, 255, 255]);
      writeFileSync(testInfo.outputPath("queued-after-removal.json"), JSON.stringify(deleted.sent, null, 2));
    } finally { await closeScratchWorkflow(page); }
  });
}

test("Channel reserves numbered names, blocks cycles, and reports global disable", async ({ page }, testInfo) => {
  await open(page, false);
  try {
    const ids = await page.evaluate(async () => {
      const app = window.app as unknown as App;
      const make = (name: string, title: string, pos: [number, number]) => {
        const node = window.LiteGraph.createNode(name) as Node;
        node.pos = pos;
        node.title = title;
        app.graph.add(node);
        return node;
      };
      const a = make("ImageScaleBy", "Scale A", [50, 80]);
      const b = make("ImageScaleBy", "Scale B", [50, 300]);
      const source = make("EmptyImage", "Independent image", [50, 500]);
      const save = make("SaveImage", "Physical control", [820, 500]);
      save.widgets.find((widget) => widget.name === "filename_prefix")!.value = `channel-cycle-${crypto.randomUUID()}`;
      source.connect(0, save, 0);
      const senders = [a, b, source].map((node, index) => {
        const name = index === 2 ? "PHOTO 2" : "PHOTO";
        const channel = make("FiLChannel", name, [460, 80 + index * 190]);
        const slot = channel.inputs.findIndex((input) => input.name === "value.value0");
        if (slot < 0) throw new Error("Missing first Channel data slot");
        channel.inputs[slot].label = name;
        channel.properties.fil_channel_names = { [channel.inputs[slot].name]: name };
        node.connect(0, channel, slot);
        return { id: channel.id, link: channel.inputs[slot].link };
      });
      // With the three sources loaded, an old "PHOTO 2" would be ambiguous.
      // Set the cycle's two stable bindings directly for the regression.
      a.properties.fil_wireless = { subs: { image: "PHOTO 3" }, sources: {
        image: JSON.stringify([String(senders[1].id), String(senders[1].link), String(b.id), 0]),
      } };
      b.properties.fil_wireless = { subs: { image: "PHOTO" }, sources: {
        image: JSON.stringify([String(senders[0].id), String(senders[0].link), String(a.id), 0]),
      } };
      const available = make("PreviewImage", "Unambiguous PHOTO 2", [825, 75]);
      available.properties.fil_wireless = { subs: { images: "PHOTO 2" }, sources: {
        images: JSON.stringify([String(senders[2].id), String(senders[2].link), String(source.id), 0]),
      } };
      const stale = make("PreviewImage", "Ambiguous older PHOTO 2", [825, 280]);
      stale.properties.fil_wireless = { subs: { images: "PHOTO 2" } };
      await window.app.loadGraphData!(app.graph.serialize());
      return { a: String(a.id), b: String(b.id), source: String(source.id),
        active: String(available.id), stale: String(stale.id), save: String(save.id) };
    });
    const channelNames = page.locator(".fil-channel-name");
    await expect.poll(async () => (await channelNames.allTextContents()).sort()).toEqual(["PHOTO", "PHOTO 2", "PHOTO 3"]);
    const cyclic = await queue(page);
    expect(cyclic.status, JSON.stringify(cyclic.body)).toBe(200);
    expect(cyclic.sent.prompt[ids.a].inputs.image).toBeUndefined();
    expect(cyclic.sent.prompt[ids.b].inputs.image).toBeUndefined();
    expect(cyclic.sent.prompt[ids.active].inputs.images).toEqual([ids.source, 0]);
    expect(cyclic.sent.prompt[ids.stale].inputs.images).toBeUndefined();
    await expect(page.getByTestId("toast").getByText("Channel skipped links that would create a dependency cycle", { exact: true })).toBeVisible();
    await history(page, cyclic.body.prompt_id);

    const native = await page.evaluate(() => (window.app as unknown as App).graphToPrompt());
    const cycle = await page.request.post("/fil_design_imagemind/workflows/resolve_wireless", {
      data: { prompt: Object.fromEntries(Object.entries(native.output).filter(([id]) => id !== ids.stale)), workflow: native.workflow },
    });
    expect(cycle.status()).toBe(400);
    expect(await cycle.json()).toMatchObject({ error: expect.stringContaining("dependency cycle") });

    await page.evaluate(async () => {
      const app = window.app as unknown as { ui: { settings: { setSettingValue(id: string, value: boolean): Promise<void> } } };
      await app.ui.settings.setSettingValue("FiL_Design_ImageMind.Wireless.Enabled", false);
    });
    await expect(page.getByText("Wireless channels are disabled", { exact: true })).toHaveCount(3);
    await expect(page.locator(".fil-channel-count")).toHaveCount(0);
    await page.screenshot({ path: testInfo.outputPath("disabled-channel.png"), animations: "disabled" });
    try {
      const off = await queue(page);
      expect(off.status, JSON.stringify(off.body)).toBe(200);
      expect(off.sent.prompt[ids.active].inputs.images).toBeUndefined();
      expect(off.sent.prompt[ids.save].inputs.images).toEqual([ids.source, 0]);
      await history(page, off.body.prompt_id);
    } finally {
      await page.evaluate(async () => {
        const app = window.app as unknown as { ui: { settings: { setSettingValue(id: string, value: boolean): Promise<void> } } };
        await app.ui.settings.setSettingValue("FiL_Design_ImageMind.Wireless.Enabled", true);
      });
    }
  } finally { await closeScratchWorkflow(page); }
});
