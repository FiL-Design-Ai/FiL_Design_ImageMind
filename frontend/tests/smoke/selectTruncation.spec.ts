import { test, expect } from "@playwright/test";
import { openBlankWorkflow, closeScratchWorkflow } from "./comfyWindow";

/**
 * Sampler and scheduler use a searchable list instead of the browser's native
 * combo popup. This needs a real ComfyUI page because the options come from
 * the running node schema and the popup is teleported to document.body.
 */
test.describe("searchable sampler and scheduler choices", () => {
  test.afterEach(async ({ page }) => {
    await closeScratchWorkflow(page).catch(() => {});
  });

  test("filters scheduler options as the user types", async ({ page }) => {
    await page.goto("/");
    await openBlankWorkflow(page);

    const result = await page.evaluate(async () => {
      const frames = async (n: number) => {
        for (let i = 0; i < n; i++) await new Promise((r) => requestAnimationFrame(r));
      };
      const node = window.LiteGraph.createNode("FiLKSampler") as {
        pos: [number, number];
        size: [number, number];
        widgets?: Array<{ name?: string; options?: { values?: string[] } }>;
      } | null;
      if (!node) throw new Error("FiLKSampler would not instantiate");
      node.pos = [40, 40];
      node.size = [180, node.size[1]];
      window.app.graph.add(node);
      await frames(90);

      const host = Object.values(
        (node as unknown as { _filVueApps?: Record<string, { host: HTMLElement }> })._filVueApps ?? {},
      )[0]?.host;
      if (!host) throw new Error("the sampler mounted no panel");

      const row = Array.from(host.querySelectorAll<HTMLElement>(".fil-combo"))
        .find((el) => (el.querySelector(".fil-combo-label")?.textContent ?? "").includes("Scheduler"));
      const trigger = row?.querySelector<HTMLButtonElement>(".fil-combo-trigger");
      if (!trigger) throw new Error("no scheduler picker in the panel");
      trigger.click();
      await frames(3);

      const search = document.body.querySelector<HTMLInputElement>(".fil-combo-search");
      if (!search) throw new Error("scheduler picker did not open its search field");
      const scheduler = node.widgets?.find((widget) => widget.name === "scheduler");
      const values = scheduler?.options?.values ?? [];
      const needle = values[0];
      if (!needle) throw new Error("the scheduler has no options");
      search.value = needle;
      search.dispatchEvent(new Event("input", { bubbles: true }));
      await frames(3);
      const matches = Array.from(document.body.querySelectorAll<HTMLElement>(".fil-combo-option-label"))
        .map((option) => option.textContent?.trim());
      return { needle, matches };
    });

    expect(result.matches).toEqual([result.needle]);
  });
});
