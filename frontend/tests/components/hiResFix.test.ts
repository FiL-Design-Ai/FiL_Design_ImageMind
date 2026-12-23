import { describe, it, expect, beforeEach, vi } from "vitest";
import { reactive, nextTick } from "vue";
import { mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import HiResFixVue from "@/components/nodes/HiResFix.vue";
import { useToastStore } from "@/stores/toastStore";

function makeState(overrides: { nodeState?: Record<string, unknown>; node?: unknown; lastRunSeed?: number | null } = {}) {
  const raw = {
    nodeState: { ...overrides.nodeState },
    initialValues: {},
    ui: {} as Record<string, unknown>,
    lastRunSeed: overrides.lastRunSeed ?? null,
  };
  Object.defineProperty(raw, "node", { value: overrides.node, enumerable: false, configurable: true });
  return reactive(raw);
}

/** A segmented control is identified by its label text; the option by its
 * (possibly emoji-prefixed) button text. */
function segmentedOption(wrapper: VueWrapper, sectionLabel: string, optionText: string) {
  const group = wrapper.findAll(".fil-w-segmented").find((g) => g.text().includes(sectionLabel));
  if (!group) throw new Error(`no segmented control labeled "${sectionLabel}"`);
  const btn = group.findAll("button.fil-w-seg").find((b) => b.text() === optionText);
  if (!btn) throw new Error(`no option "${optionText}" in "${sectionLabel}"`);
  return btn;
}

function seedPill(wrapper: VueWrapper, index: number) {
  return wrapper.findAll(".fil-w-seedrow-pill")[index];
}

function resolutionGraph() {
  const width = { name: "width", value: 768 };
  const latent = {
    id: 1, type: "EmptyLatentImage", widgets: [width, { name: "height", value: 520 }],
  };
  const scriptOutput = { name: "script", links: [9] };
  const scaleInput = { name: "upscale_by", widget: {}, link: null as number | null };
  const sampler = {
    id: 3, type: "FiLKSampler", inputs: [
      { name: "latent", link: 8 }, { name: "script", link: 9 }, { name: "vae", link: 10 },
    ],
  };
  const script = {
    id: 2, inputs: [scaleInput], outputs: [scriptOutput],
    graph: {
      links: {
        8: { origin_id: 1, origin_slot: 0, target_id: 3, target_slot: 0 },
        9: { origin_id: 2, origin_slot: 0, target_id: 3, target_slot: 1 },
      },
      getNodeById: (id: number) => id === 1 ? latent : id === 3 ? sampler : null,
    },
  };
  Object.assign(sampler, { graph: script.graph });
  return { script, scriptOutput, scaleInput, width };
}

describe("HiResFix.vue upscale type", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("updates the latent estimate on upstream resize and drops it when the script is disconnected", async () => {
    const graph = resolutionGraph();
    vi.useFakeTimers();
    const wrapper = mount(HiResFixVue, { props: {
      state: makeState({ node: graph.script, nodeState: { upscale_type: "latent", iterations: 2, upscale_by: 1.5 } }) as never,
    } });
    try {
      const estimate = () => wrapper.get(".hrf-resolution-estimate strong").text();
      // Height: 65 → round(97.5) = 98 → 147 cells.
      expect(estimate()).toBe("768 × 520 → 1728 × 1176");
      graph.width.value = 1024;
      vi.advanceTimersByTime(250);
      await nextTick();
      expect(estimate()).toBe("1024 × 520 → 2304 × 1176");
      graph.scaleInput.link = 11;
      vi.advanceTimersByTime(250);
      await nextTick();
      expect(estimate()).toBe("1024 × 520 → —");
      graph.scriptOutput.links = [];
      vi.advanceTimersByTime(250);
      await nextTick();
      expect(wrapper.find(".hrf-resolution").exists()).toBe(false);
    } finally {
      wrapper.unmount();
      vi.useRealTimers();
    }
  });

  it("uses one pixel pass and accounts for encoding back to the latent grid", () => {
    const graph = resolutionGraph();
    const wrapper = mount(HiResFixVue, { props: {
      state: makeState({ node: graph.script, nodeState: {
        upscale_type: "pixel", pixel_upscaler: "x.pth", iterations: 3, upscale_by: 1.25,
      } }) as never,
    } });
    try {
      expect(wrapper.get(".hrf-resolution-estimate strong").text()).toBe("768 × 520 → 960 × 648");
    } finally {
      wrapper.unmount();
    }
  });

  it("reflects repeated passes, pixel-only upscale and bypass in the scale plan", async () => {
    const state = makeState({ nodeState: { upscale_type: "both", iterations: 3, upscale_by: 2, pixel_upscaler: "x.pth" } });
    const panel = mount(HiResFixVue, { props: { state: state as never } });
    const factor = () => panel.get(".hrf-factor").text();
    expect(factor()).toBe("8×");
    state.nodeState.upscale_type = "pixel";
    await nextTick();
    expect(factor()).toBe("2×");
    state.nodeState.iterations = 0;
    await nextTick();
    expect(factor()).toBe("1×");
  });

  it("defaults to auto and shows settings for both model paths", () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    expect(segmentedOption(wrapper, "Upscale type", "auto").attributes("aria-pressed")).toBe("true");
    expect(wrapper.text()).toContain("Latent upscaler");
    expect(wrapper.text()).toContain("Pixel upscaler");
    expect(wrapper.get(".fil-hrf-auto-note").text()).toContain("Ideogram 4.6");
  });

  it("preserves zero fields and restored denoise when the saved mode changes", async () => {
    const state = makeState({ nodeState: { upscale_type: "latent", denoise: 0, iterations: 0 } });
    const wrapper = mount(HiResFixVue, { props: { state: state as never } });
    const denoise = () => wrapper.get<HTMLInputElement>('input[aria-label*="Denoise"]').element.value;
    const iterations = () => wrapper.get<HTMLInputElement>(".fil-iterations-row input").element.value;

    expect(denoise()).toBe("0");
    expect(iterations()).toBe("0");

    Object.assign(state.nodeState, { upscale_type: "both", denoise: 0.18 });
    await nextTick();
    expect(denoise()).toBe("0.18");
    expect(iterations()).toBe("0");
    expect(state.nodeState.denoise).toBe(0.18);
  });

  it("switches to the pixel upscaler when upscale type is 'pixel'", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    await segmentedOption(wrapper, "Upscale type", "pixel").trigger("click");
    await nextTick();
    expect(wrapper.text()).toContain("Pixel upscaler");
    expect(wrapper.text()).not.toContain("Latent upscaler");
  });

  // Confirmed against common/sampling.py's hires-fix helper: the "both" path
  // decodes to pixels and always drives the pixel upscaler — latent_upscaler
  // is only ever read on the exact "latent" branch — so the panel is right to
  // keep the latent dropdown hidden here, not an oversight.
  it("shows only the pixel upscaler for 'both' (latent_upscaler is unused on that path)", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    await segmentedOption(wrapper, "Upscale type", "both").trigger("click");
    await nextTick();
    expect(wrapper.text()).not.toContain("Latent upscaler");
    expect(wrapper.text()).toContain("Pixel upscaler");
  });

  it("hides re-sample controls in 'pixel' mode and shows pure upscale note", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    // Auto shows the resampling controls used by other models.
    expect(wrapper.text()).toContain("Denoise");
    expect(wrapper.text()).toContain("Hires steps");
    expect(wrapper.text()).toContain("Seed source");
    expect(wrapper.find(".fil-hrf-pixel-note").exists()).toBe(false);

    // Switching to 'pixel' hides resample controls and displays notice
    await segmentedOption(wrapper, "Upscale type", "pixel").trigger("click");
    await nextTick();
    expect(wrapper.find(".fil-hrf-pixel-note").exists()).toBe(true);
    expect(wrapper.text()).not.toContain("Denoise");
    expect(wrapper.text()).not.toContain("Hires steps");
    expect(wrapper.text()).not.toContain("Seed source");
    expect(wrapper.text()).not.toContain("ADVANCED");

    // Switching to 'both' restores resample controls and hides notice
    await segmentedOption(wrapper, "Upscale type", "both").trigger("click");
    await nextTick();
    expect(wrapper.find(".fil-hrf-pixel-note").exists()).toBe(false);
    expect(wrapper.text()).toContain("Denoise");
    expect(wrapper.text()).toContain("Hires steps");
    expect(wrapper.text()).toContain("Seed source");
    expect(wrapper.text()).toContain("ADVANCED");
  });
});

describe("HiResFix.vue advanced / ControlNet section", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("starts with the ADVANCED section collapsed but keeps Iterations in view", () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    expect(wrapper.text()).not.toContain("Hires checkpoint");
    // Iterations is an everyday control — it lives right after Hires steps,
    // not behind the ADVANCED fold.
    expect(wrapper.text()).toContain("Iterations");
  });

  it("expanding ADVANCED reveals the checkpoint/ControlNet controls, CN fields still hidden", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    const header = wrapper.findAll(".fil-w-section").find((h) => h.text().includes("ADVANCED"));
    expect(header).toBeTruthy();
    await header!.trigger("click");
    await nextTick();

    expect(wrapper.text()).toContain("Hires checkpoint");
    expect(wrapper.text()).toContain("Use ControlNet");
    expect(wrapper.text()).not.toContain("ControlNet model");
  });

  it("turning Use ControlNet on reveals the CN model/strength/preprocessor fields", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    await wrapper.findAll(".fil-w-section").find((h) => h.text().includes("ADVANCED"))!.trigger("click");
    await nextTick();

    await segmentedOption(wrapper, "Use ControlNet", "🕹️ ON").trigger("click");
    await nextTick();

    expect(wrapper.text()).toContain("ControlNet model");
    expect(wrapper.text()).toContain("Strength");
    expect(wrapper.text()).toContain("Preprocessor");
  });
});

describe("HiResFix.vue seed handling", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("hides the own-seed row while Seed source is 'same seed'", () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    expect(wrapper.find(".fil-w-seedrow").exists()).toBe(false);
  });

  it("reveals the own-seed row when Seed source switches to own", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState() as never } });
    await segmentedOption(wrapper, "Seed source", "🎲 own").trigger("click");
    await nextTick();
    expect(wrapper.find(".fil-w-seedrow").exists()).toBe(true);
  });

  it("pins control_after_generate to fixed while same-seed is on, switches to randomize for own+random", async () => {
    const ctrl = { name: "control_after_generate", value: "" };
    const node = { widgets: [ctrl] };
    const wrapper = mount(HiResFixVue, { props: { state: makeState({ node }) as never } });
    await nextTick();
    expect(ctrl.value).toBe("fixed");

    await segmentedOption(wrapper, "Seed source", "🎲 own").trigger("click");
    await nextTick();
    expect(ctrl.value).toBe("randomize");
  });

  it("newFixedSeed sets a positive fixed seed and pins control_after_generate", async () => {
    const state = makeState();
    const wrapper = mount(HiResFixVue, { props: { state: state as never } });
    await segmentedOption(wrapper, "Seed source", "🎲 own").trigger("click");
    await nextTick();

    await seedPill(wrapper, 2).trigger("click"); // "New fixed"
    await nextTick();

    expect(state.nodeState.seed_mode).toBe("fixed");
    expect(typeof state.nodeState.seed).toBe("number");
    expect(state.nodeState.seed as number).toBeGreaterThan(0);
    const field = wrapper.find<HTMLInputElement>(".fil-w-seedrow-field");
    expect(field.element.value).toBe(String(state.nodeState.seed));
  });

  it("useLastSeed warns when no last-run seed is recorded", async () => {
    const wrapper = mount(HiResFixVue, { props: { state: makeState({ lastRunSeed: null }) as never } });
    await segmentedOption(wrapper, "Seed source", "🎲 own").trigger("click");
    await nextTick();

    await seedPill(wrapper, 1).trigger("click"); // "Use last"
    await nextTick();

    const items = useToastStore().items;
    expect(items.some((i) => i.level === "warning" && i.text.includes("No last-run seed"))).toBe(true);
  });

  it("useLastSeed applies props.state.lastRunSeed as a fixed seed when present", async () => {
    const state = makeState({ lastRunSeed: 777 });
    const wrapper = mount(HiResFixVue, { props: { state: state as never } });
    await segmentedOption(wrapper, "Seed source", "🎲 own").trigger("click");
    await nextTick();

    await seedPill(wrapper, 1).trigger("click"); // "Use last"
    await nextTick();

    expect(state.nodeState.seed_mode).toBe("fixed");
    expect(state.nodeState.seed).toBe(777);
  });

  // Stock ComfyUI grays a linked seed widget out; the panel's seed source
  // choice and random/fixed pills would edit a value the link overwrites.
  it("locks the seed source and the own-seed row while the seed socket carries a link", async () => {
    const node = { widgets: [], inputs: [{ name: "seed", widget: {}, link: 7 }] };
    const state = makeState({ node, nodeState: { use_same_seed: false } });
    const wrapper = mount(HiResFixVue, { props: { state: state as never } });
    await nextTick();

    const group = wrapper.findAll(".fil-w-segmented").find((g) => g.text().includes("Seed source"))!;
    for (const b of group.findAll("button.fil-w-seg")) {
      expect((b.element as HTMLButtonElement).disabled).toBe(true);
    }
    for (const p of wrapper.findAll(".fil-w-seedrow-pill")) {
      expect((p.element as HTMLButtonElement).disabled).toBe(true);
    }
    const field = wrapper.find<HTMLInputElement>(".fil-w-seedrow-field");
    expect(field.element.disabled).toBe(true);
  });
});
