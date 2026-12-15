import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

for (const language of ["en", "ru"] as const) {
const wording = language === "ru" ? {
  automatic: "Назначено автоматически", explicit: "Назначено вручную",
  nameMismatch: "Другое имя поля — выберите явно", blocked: "Отключено для этого входа",
  mismatch: "Несовместимые типы",
} : {
  automatic: "Assigned automatically", explicit: "Assigned manually",
  nameMismatch: "Different field name — select explicitly", blocked: "Disabled for this input",
  mismatch: "Incompatible types",
};
test(`target reasons update live and an incompatible subscription stays visible (${language})`, async ({ page }, testInfo) => {
  await page.route("**/fil_design_imagemind/locale/*", (route) => route.fulfill({
    contentType: "application/json", body: readFileSync(resolve(`../data/locales/${language}.json`), "utf8"),
  }));
  await page.goto("/");
  await openBlankWorkflow(page);
  const closeGallery = page.getByRole("dialog").getByRole("button", { name: "Close dialog", exact: true });
  await page.addLocatorHandler(closeGallery, async () => { await closeGallery.click(); }, { times: 1 });
  try {
    const ids = await page.evaluate(() => {
      type Node = {
        id: number; title: string; pos: number[]; inputs: Array<{ name: string; label?: string }>;
        outputs: Array<{ name: string; label?: string }>; properties: Record<string, unknown>;
        connect(s: number, t: Node, i: number): unknown;
      };
      const make = (name: string, pos: number[]) => {
        const node = window.LiteGraph.createNode(name) as Node;
        node.pos = pos;
        window.app.graph.add(node);
        return node;
      };
      const source = make("PrimitiveInt", [40, 100]);
      source.title = "Seed source";
      const channel = make("FiLChannel", [500, 100]);
      const receiver = make("KSampler", [1000, 100]);
      source.outputs[0].name = "seed";
      source.outputs[0].label = "seed";
      const index0 = channel.inputs.findIndex(slot => slot.name === "value.value0");
      if (index0 < 0) throw new Error("Missing first Channel socket");
      channel.inputs[index0].label = "seed";
      channel.properties.fil_channel_names = { [channel.inputs[index0].name]: "seed" };
      source.connect(0, channel, index0);
      window.app.canvas?.centerOnNode?.(channel);
      window.app.canvas?.setDirty?.(true, true);
      return { channel: channel.id, receiver: receiver.id };
    });
    await page.locator(".fil-channel-gear").click();
    const seed = page.locator(".fil-channel-target").filter({ has: page.locator(".fil-channel-target-input", { hasText: /^seed$/ }) });
    const steps = page.locator(".fil-channel-target").filter({ has: page.locator(".fil-channel-target-input", { hasText: /^steps$/ }) });
    await expect(page.locator(".fil-channel-origin")).toContainText("Seed source");
    await expect(seed.locator(".fil-channel-target-reason")).toHaveText(wording.automatic);
    await expect(steps.locator(".fil-channel-target-reason")).toHaveText(wording.nameMismatch);
    await seed.getByRole("switch").click();
    await expect(seed.locator(".fil-channel-target-reason")).toHaveText(wording.blocked);
    await expect(seed.getByRole("switch")).toHaveAttribute("aria-checked", "false");
    await steps.getByRole("switch").click();
    await expect(steps.locator(".fil-channel-target-reason")).toHaveText(wording.explicit);
    await expect(steps.getByRole("switch")).toHaveAttribute("aria-checked", "true");
    await page.screenshot({ path: testInfo.outputPath("channel-diagnostics-assigned.png"), animations: "disabled" });

    await page.evaluate((ids) => {
      const receiver = window.app.graph._nodes.find((n) => (n as { id: number }).id === ids.receiver) as {
        inputs: Array<{ name: string; type: string }>;
      };
      receiver.inputs.find((input) => input.name === "steps")!.type = "FLOAT";
    }, ids);
    await expect(steps.locator(".fil-channel-target-reason")).toHaveText(`${wording.mismatch}: INT → FLOAT`);
    await expect(steps.getByRole("switch")).toHaveCount(0);
    const geometry = await steps.evaluate((row) => {
      const rect = row.getBoundingClientRect();
      const reason = row.querySelector(".fil-channel-target-reason")!.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0 && reason.right <= rect.right && reason.bottom <= rect.bottom;
    });
    expect(geometry).toBe(true);
    await page.screenshot({ path: testInfo.outputPath("channel-diagnostics-mismatch.png"), animations: "disabled" });

    await page.evaluate(async (ids) => {
      type Node = { id: number; title: string; pos: number[]; inputs: Array<{ name: string; type: string }>;
        disconnectInput(i: number): void; connect(s: number, t: unknown, i: number): unknown };
      const receiver = window.app.graph._nodes.find((n) => (n as Node).id === ids.receiver) as Node;
      receiver.inputs.find((input) => input.name === "steps")!.type = "INT";
      const source = window.LiteGraph.createNode("PrimitiveString") as Node;
      source.pos = [40, 400];
      source.title = "Text source";
      window.app.graph.add(source);
      const channel = window.app.graph._nodes.find((n) => (n as Node).id === ids.channel) as Node;
      channel.disconnectInput(channel.inputs.findIndex(slot => slot.name === "value.value0"));
      for (let i = 0; i < 3; i++) await new Promise((r) => requestAnimationFrame(r));
      if (!source.connect(0, channel, channel.inputs.findIndex(slot => slot.name === "value.value0"))) throw new Error("new source did not connect");
    }, ids);
    await page.locator(".fil-channel-gear").click();
    // A replacement wire does not inherit the subscription to the old source.
    await expect(steps).toHaveCount(0);
    await expect(page.locator(".fil-channel-origin")).toContainText("Text source");
  } finally { await closeScratchWorkflow(page); }
});
}
