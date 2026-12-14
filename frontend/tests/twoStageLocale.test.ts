import { reactive } from "vue";
import { expect, it, vi } from "vitest";
// @ts-expect-error The runtime panel is implemented in JavaScript.
import { attachTwoStage } from "../src/ui/shared/two-stage.js";

const language = vi.hoisted(() => ({ set: null as null | ((lang: string) => void) }));
vi.mock("@/composables/useI18n", () => {
  const state = reactive({ lang: "en" });
  language.set = (lang) => { state.lang = lang; };
  return { useI18n: () => ({ state }) };
});
vi.mock("@/nodes2/graphAccess", () => ({
  inputConnected: () => false,
  inputLinkId: () => null,
}));
vi.mock("../src/ui/shared/preview-controls.js", () => ({ attachPreviewControls: () => () => {} }));

it("translates the open stage panel in both directions while preserving values and focus", () => {
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  const values = {
    seed: 24, control_after_generate: "fixed", settings_mode: "auto", handoff_percent: 30,
    auto_profile: "balanced", stage1_steps: 52, stage2_steps: 12, stage1_cfg: 3.5, stage2_cfg: 1,
    stage1_sampler_name: "euler", stage2_sampler_name: "euler",
    stage1_scheduler: "simple", stage2_scheduler: "simple",
    final_width: 800, final_height: 600, upscale_method: "bicubic",
    zero_negative_stage2: true, preview_method: "none",
  };
  const node = {
    type: "FiLTwoStageSamplerV2", size: [496, 610], inputs: [],
    widgets: Object.entries(values).map(([name, value]) => ({ name, value })),
    graph: { change: vi.fn() },
  };
  const host = document.createElement("div");
  host.innerHTML = '<div class="fil-node-shell"></div>';
  document.body.append(host);
  const state = { nodeState: { ...values }, ui: { twoStageAdvanced: true } };
  const mounted = attachTwoStage(node, host, { state });
  const seed = host.querySelector<HTMLInputElement>('[data-field="seed"]')!;
  const profile = host.querySelector<HTMLSelectElement>('[data-field="auto_profile"]')!;
  const preview = host.querySelector<HTMLSelectElement>('[data-field="preview_method"]')!;
  try {
    expect(seed.getAttribute("aria-label")).toBe("Seed");
    seed.focus();
    language.set!("ru");
    expect(document.activeElement).toBe(seed);
    expect(seed.getAttribute("aria-label")).toBe("Сид");
    expect(seed.value).toBe("24");
    const dice = host.querySelector<HTMLButtonElement>(".fil-new-fixed-seed")!;
    expect(dice.title).toBe("Новый случайный фиксированный сид");
    expect(host.querySelector(".summary")?.textContent).toContain("Дополнительно");
    expect(host.querySelector(".summary")?.getAttribute("aria-expanded")).toBe("true");
    expect(host.querySelector(".swap-size")?.getAttribute("title")).toBe("Поменять ширину и высоту");
    expect(profile.selectedOptions[0].textContent).toBe("Сбалансированный");
    expect(preview.selectedOptions[0].textContent).toBe("Выкл.");
    expect(profile.value).toBe("balanced");
    expect(preview.value).toBe("none");
    language.set!("en");
    expect(seed.getAttribute("aria-label")).toBe("Seed");
    expect(profile.selectedOptions[0].textContent).toBe("Balanced");
    expect(preview.selectedOptions[0].textContent).toBe("none");
    expect(state.nodeState).toEqual(values);
    expect(node.graph.change).not.toHaveBeenCalled();
    expect(dice.title).toBe("New fixed random seed");
    state.nodeState.control_after_generate = "randomize";
    dice.click();
    expect(state.nodeState.control_after_generate).toBe("fixed");
    expect(state.nodeState.seed).not.toBe(24);
    expect(node.graph.change).toHaveBeenCalledTimes(1);
  } finally {
    mounted.dispose();
    host.remove();
    vi.unstubAllGlobals();
  }
});
