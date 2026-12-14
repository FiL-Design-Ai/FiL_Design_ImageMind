import { expect, it, vi } from "vitest";
// @ts-expect-error The runtime dock is an untyped JS module.
import { dockStagePorts } from "@/ui/shared/stage-ports.js";

it("keeps unchanged socket rows untouched on unrelated graph refreshes", () => {
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("performance", { getEntriesByType: () => [] });
  const frame = document.createElement("div");
  frame.innerHTML = '<div data-fil-field="seed"></div><div class="lg-node-widget"><i data-slot-key="1-in-0"></i></div>';
  Object.defineProperty(frame.firstElementChild, "offsetHeight", { value: 24 });
  const slot = { name: "seed", label: "Seed", widget: {} };
  const dock = dockStagePorts(frame, { inputs: [slot] }, {}, ["seed"]);
  const row = frame.lastElementChild as HTMLElement;
  const observer = new MutationObserver(() => {});
  try {
    dock.sync();
    expect(row.dataset.stageSocket).toBe("seed");
    observer.observe(row, { attributes: true });
    dock.sync();
    expect(observer.takeRecords()).toHaveLength(0);
    slot.label = "Updated";
    dock.sync();
    expect(row.title).toBe("Updated");
  } finally {
    observer.disconnect();
    dock.dispose();
    vi.unstubAllGlobals();
  }
});
