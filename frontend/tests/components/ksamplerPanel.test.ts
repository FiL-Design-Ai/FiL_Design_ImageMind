import { describe, it, expect, beforeEach, vi } from "vitest";
import { reactive, nextTick } from "vue";
import { mount, flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import KSamplerPanel from "@/components/nodes/KSamplerPanel.vue";
import { attachKSamplerPortOrder } from "@/ui/ksampler/port-order.js";
import type { LGraphNode, LGraphSlot } from "@/types/comfy";

vi.mock("@/ui/jelly/widget-motion.js", () => ({
  widgetMotionPreference: () => ({ disabled: true, subscribe: () => () => {} }),
}));
vi.mock("@/ui/jelly/jelly-sally-motion.js", () => ({
  createSallyJellyMotion: () => ({
    setValue: () => {}, setRaised: () => {}, move: () => {}, destroy: () => {},
  }),
}));

/**
 * FiLKSampler kept its native ComfyUI widgets until now, and the reason it was
 * allowed to is the reason this file exists: a KSampler panel is only an
 * improvement if it drives the *same* values the stock widgets did. Every test
 * here is about not diverging from the node's schema.
 */

function makeState(overrides: { nodeState?: Record<string, unknown>; node?: unknown } = {}) {
  const raw = {
    nodeState: { ...overrides.nodeState },
    initialValues: {},
    ui: {} as Record<string, unknown>,
  };
  Object.defineProperty(raw, "node", { value: overrides.node, enumerable: false, configurable: true });
  return reactive(raw);
}

/** A node whose sampler list is not the one any literal in the panel could hold. */
function nodeWithSamplers(values: string[]) {
  return {
    widgets: [
      { name: "sampler_name", value: values[0], options: { values } },
      { name: "scheduler", value: "karras", options: { values: ["karras", "sgm_uniform"] } },
    ],
    inputs: [],
  };
}

describe("KSamplerPanel.vue", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("uses compact ranges while preserving and editing values outside them", async () => {
    const state = makeState({ nodeState: { steps: 101, cfg: 14.5, denoise: 0.53 } });
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    const steps = wrapper.get<HTMLInputElement>('input[type=range][aria-label="Steps"]');
    const cfg = wrapper.get<HTMLInputElement>('input[type=range][aria-label="CFG"]');
    expect(steps.element.max).toBe("100");
    expect(cfg.element.max).toBe("10");
    expect(steps.attributes("aria-valuetext")).toBe("101");
    expect(cfg.attributes("aria-valuetext")).toBe("14.5");
    expect(state.nodeState).toMatchObject({ steps: 101, cfg: 14.5, denoise: 0.53 });

    await cfg.trigger("keydown", { key: "Enter" });
    const exact = wrapper.get('input[aria-label="Exact CFG"]');
    expect(exact.attributes("max")).toBe("100");
    await exact.setValue("27.5");
    await wrapper.get(".fil-ks-jelly-edit").trigger("submit");
    expect(state.nodeState.cfg).toBe(27.5);
    await steps.setValue("70");
    expect(state.nodeState.steps).toBe(70);
    wrapper.unmount();
  });

  it("keeps Seed steps and stock generation modes on the same row", async () => {
    const state = makeState({ nodeState: { seed: 3, control_after_generate: "fixed" } });
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    const row = wrapper.get(".fil-ks-seed");
    await row.get('[aria-label="Increment"]').trigger("click");
    expect(state.nodeState.seed).toBe(4);
    await row.get('[aria-label="Decrement"]').trigger("click");
    expect(state.nodeState.seed).toBe(3);
    await row.get(".fil-combo-trigger").trigger("click");
    await nextTick();
    const options = Array.from(document.body.querySelectorAll<HTMLButtonElement>(".fil-combo-option"));
    expect(options.map((option) => option.title)).toEqual(["fixed", "increment", "decrement", "randomize"]);
    options.at(-1)?.click();
    expect(state.nodeState.control_after_generate).toBe("randomize");
    const dice = row.get(".fil-new-fixed-seed");
    expect(dice.attributes("title")).toBe("New fixed random seed");
    await dice.trigger("click");
    expect(state.nodeState.control_after_generate).toBe("fixed");
    const first = state.nodeState.seed;
    expect(Number.isSafeInteger(first)).toBe(true);
    expect(first).not.toBe(3);
    await dice.trigger("click");
    expect(state.nodeState.seed).not.toBe(first);
    wrapper.unmount();
  });

  it("orders Classic sockets visually and serializes their original order and positions", () => {
    const outputs: LGraphSlot[] = [
      { name: "model", type: "MODEL", pos: [390, 14] },
      { name: "latent", type: "LATENT", links: [9] },
      { name: "image", type: "IMAGE", links: [8] },
    ];
    const inputs: LGraphSlot[] = [
      { name: "script", type: "FIL_HIRES_SCRIPT" },
      { name: "latent", type: "LATENT" },
    ];
    const node = {
      inputs, outputs, size: [400, 450], arrange: vi.fn(),
      onSerialize: vi.fn(), onRemoved: vi.fn(),
    } satisfies LGraphNode;
    vi.stubGlobal("LiteGraph", { vueNodesMode: false, NODE_SLOT_HEIGHT: 20 });
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      disconnect() {}
    });
    try {
      attachKSamplerPortOrder(node, undefined);
      node.arrange();
      expect(inputs.map((input) => input.pos)).toEqual([[2, 34], [2, 14]]);
      expect(outputs.map((output) => output.pos)).toEqual([[398, 54], [398, 14], [398, 34]]);
      const archive = { inputs, outputs };
      node.onSerialize(archive);
      expect(archive.inputs[0].pos).toBeUndefined();
      expect(archive.outputs.map((output) => output.pos)).toEqual([[390, 14], undefined, undefined]);
      expect(archive.outputs.map((output) => [output.name, output.links])).toEqual([
        ["model", undefined], ["latent", [9]], ["image", [8]],
      ]);
      expect(outputs.map((output) => output.pos)).toEqual([[398, 54], [398, 14], [398, 34]]);
    } finally {
      node.onRemoved();
      vi.unstubAllGlobals();
    }
  });

  it("reads the sampler list from the running ComfyUI, not from a literal", async () => {
    // Sampler packs add entries; a hardcoded list would hide every sampler the
    // panel had not been told about, which is worse than the plain widget was.
    const node = nodeWithSamplers(["res_2m", "gradient_estimation", "euler"]);
    const wrapper = mount(KSamplerPanel, { props: { state: makeState({ node }) as never } });
    await wrapper.findAll(".fil-ks-choice .fil-combo-trigger")[0].trigger("click");
    await nextTick();
    const options = Array.from(document.body.querySelectorAll(".fil-combo-option-label"))
      .map((option) => option.textContent?.trim());
    expect(options).toEqual(["res_2m", "gradient_estimation", "euler"]);
    wrapper.unmount();
  });

  it("opens a searchable compact sampler list with keyboard selection in the modern panel", async () => {
    const node = nodeWithSamplers(["euler", "dpmpp_2m"]);
    const state = makeState({ node, nodeState: { sampler_name: "euler" } });
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    const trigger = wrapper.get(".fil-ks-choice .fil-combo-trigger");
    await trigger.trigger("keydown", { key: "Enter" });
    const popup = document.body.querySelector(".fil-combo-panel.is-compact");
    expect(popup).not.toBeNull();
    const search = popup!.querySelector<HTMLInputElement>(".fil-combo-search");
    expect(search).not.toBeNull();
    const selected = popup!.querySelector('[aria-selected="true"]');
    expect(selected?.querySelector(".fil-combo-option-label")?.textContent?.trim()).toBe("euler");
    expect(selected?.querySelector('[aria-hidden="true"]')?.textContent).toBe("✓");
    search!.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    search!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    await nextTick();
    expect(state.nodeState.sampler_name).toBe("dpmpp_2m");
    wrapper.unmount();
  });

  it("starts with the advanced fields folded away", () => {
    const wrapper = mount(KSamplerPanel, { props: { state: makeState() as never } });
    expect(wrapper.text()).toContain("Steps");
    expect(wrapper.text()).not.toContain("Bongmath");
    expect(wrapper.find('input[aria-label="Start step"]').exists()).toBe(false);
  });

  it("appends the step range and noise controls to the existing Advanced settings", async () => {
    const state = makeState();
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    (state.ui as Record<string, unknown>).collapsed_advanced = false;
    await nextTick();
    const labels = ["Eta", "Bongmath", "Preview", "VAE decode", "Add noise", "Start step", "End step", "Keep leftover noise"];
    const positions = labels.map((label) => wrapper.text().indexOf(label));
    expect(positions.every((position, index) => position > (positions[index - 1] ?? -1))).toBe(true);
  });

  it("uses the legacy sampling defaults and writes Advanced edits to the corresponding widgets", async () => {
    const state = makeState();
    state.ui.collapsed_advanced = false;
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    const addNoise = wrapper.get('button[aria-label="Add noise"]');
    const keepNoise = wrapper.get('button[aria-label="Keep leftover noise"]');
    expect(addNoise.attributes("aria-checked")).toBe("true");
    expect(keepNoise.attributes("aria-checked")).toBe("true");
    await addNoise.trigger("click");
    await keepNoise.trigger("click");

    for (const [label, fallback, min, edit] of [["Start step", "0", "0", "2"], ["End step", "-1", "-1", "9"]]) {
      const input = wrapper.get<HTMLInputElement>(`input[aria-label="${label}"]`);
      expect(input.element.value).toBe(fallback);
      expect(input.attributes()).toMatchObject({ min, max: "10000", step: "1" });
      await input.trigger("focus");
      await input.setValue(edit);
      await input.trigger("keydown", { key: "Enter" });
    }

    expect(state.nodeState).toMatchObject({
      add_noise: false, start_at_step: 2, end_at_step: 9, keep_leftover_noise: false,
    });
  });

  it("keeps the noise and range controls available with external NOISE and SIGMAS", async () => {
    const node = {
      ...nodeWithSamplers(["euler"]),
      inputs: [{ name: "noise", link: 7 }, { name: "sigmas", link: 8 }],
    };
    const state = makeState({ node, nodeState: { seed: 8123 } });
    state.ui.collapsed_advanced = false;
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    await nextTick();
    expect(wrapper.get<HTMLInputElement>('input[aria-label="Seed"]').element.disabled).toBe(true);
    expect(wrapper.get<HTMLInputElement>('input[aria-label="Steps"]').element.disabled).toBe(true);
    expect(wrapper.get<HTMLInputElement>('input[aria-label="Start step"]').element.disabled).toBe(false);
    expect(wrapper.get<HTMLInputElement>('input[aria-label="End step"]').element.disabled).toBe(false);
    const addNoise = wrapper.get<HTMLButtonElement>('button[aria-label="Add noise"]');
    expect(addNoise.element.disabled).toBe(false);
    await addNoise.trigger("click");
    expect(state.nodeState).toMatchObject({ seed: 8123, add_noise: false });
  });

  it("writes an edited value back under the widget's own name", async () => {
    const state = makeState();
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    const stepsInput = wrapper.get('input[aria-label="Steps"]');
    await stepsInput.trigger("focus");
    await stepsInput.setValue("35");
    await stepsInput.trigger("keydown", { key: "Enter" });
    expect(state.nodeState.steps).toBe(35);
  });

  it("falls back to the schema default rather than NaN for an unreadable value", () => {
    // A workflow saved by an older build can hold a string here; Number("") is
    // 0 and Number("x") is NaN, and either one silently becomes the sampled
    // step count.
    const state = makeState({ nodeState: { steps: "not a number" } });
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    expect((wrapper.get('input[aria-label="Steps"]').element as HTMLInputElement).value).toBe("20");
  });

  it("writes the seed under its own name, the field the prompt is built from", async () => {
    // The panel's only seed path is the generic numberField, which writes
    // nodeState and lets createSyncedNodeState carry it to the native widget.
    // Its two siblings, HiResFix and OpticScanner, also write the widget by
    // hand; this one does not, so nothing else in the suite covered the seed
    // reaching anything at all. tests/nodeStateMirror.test.ts guards the other
    // half — that the mirror is installed for this module.
    const state = makeState();
    const wrapper = mount(KSamplerPanel, { props: { state: state as never } });
    const seedInput = wrapper.findAll("input.fil-w-num")[0];
    await seedInput.trigger("focus");
    await seedInput.setValue("123456");
    await seedInput.trigger("keydown", { key: "Enter" });
    expect(state.nodeState.seed).toBe(123456);
  });

  // The sampler and scheduler combos were deliberately left without an input
  // socket for a long time (see the comment on KSAMPLER_SOCKET_INPUTS). Now
  // that they have one, the panel has to react to a wire the same way the
  // numeric fields do — an editable combo next to a live link would let the
  // user set a value the graph immediately overwrites.
  it("locks the sampler combo while its input socket carries a link", async () => {
    const node = {
      ...nodeWithSamplers(["euler", "dpmpp_2m"]),
      inputs: [
        { name: "sampler_name", widget: {}, link: 7 },
        { name: "scheduler", widget: {}, link: null },
      ],
    };
    const wrapper = mount(KSamplerPanel, { props: { state: makeState({ node }) as never } });
    // useWidgetSockets reads the links in onMounted, so the lock lands on the
    // render after the first one.
    await nextTick();
    const combos = wrapper.findAll(".fil-ks-choice .fil-combo-trigger");
    expect((combos[0].element as HTMLButtonElement).disabled).toBe(true);
    expect((combos[1].element as HTMLButtonElement).disabled).toBe(false);
  });

  it("leaves both combos editable when nothing is connected", () => {
    const node = nodeWithSamplers(["euler", "dpmpp_2m"]);
    const wrapper = mount(KSamplerPanel, { props: { state: makeState({ node }) as never } });
    const combos = wrapper.findAll(".fil-ks-choice .fil-combo-trigger");
    expect((combos[0].element as HTMLButtonElement).disabled).toBe(false);
    expect((combos[1].element as HTMLButtonElement).disabled).toBe(false);
  });

  // Stock ComfyUI grays control_after_generate out while the seed input is
  // linked — the value the combo would cycle is no longer the widget's own.
  it("grays the after-generate combo out while the seed socket carries a link", async () => {
    const node = {
      ...nodeWithSamplers(["euler", "dpmpp_2m"]),
      inputs: [{ name: "seed", widget: {}, link: 7 }],
    };
    const wrapper = mount(KSamplerPanel, { props: { state: makeState({ node }) as never } });
    await nextTick();
    const seedMode = wrapper.get<HTMLButtonElement>(".fil-ks-seed .fil-combo-trigger");
    expect(wrapper.get<HTMLButtonElement>(".fil-new-fixed-seed").element.disabled).toBe(true);
    const combos = wrapper.findAll(".fil-ks-choice .fil-combo-trigger");
    expect(seedMode.element.disabled).toBe(true);
    expect((combos[0].element as HTMLButtonElement).disabled).toBe(false);
  });

  it("keeps CFG driven by the guider until the script chain includes HighRes Fix", async () => {
    const noiseControl = { comfyClass: "FiLNoiseControl", inputs: [{ name: "script", link: null as number | null }] };
    const hiresFix = { comfyClass: "FiLHighResFix", widgets: [{ name: "upscale_type", value: "auto" }] };
    const graph = {
      links: { 7: { origin_id: 7 }, 8: { origin_id: 8 } },
      getNodeById: (id: number) => id === 7 ? noiseControl : hiresFix,
    };
    const node = {
      ...nodeWithSamplers(["euler"]), graph,
      inputs: [{ name: "guider", link: 6 }, { name: "script", link: 7 }],
    };
    Object.assign(noiseControl, { graph });
    const wrapper = mount(KSamplerPanel, { props: { state: makeState({ node }) as never } });
    try {
      const cfg = wrapper.get<HTMLInputElement>('input[aria-label="CFG"]').element;
      expect(cfg.disabled).toBe(true);
      noiseControl.inputs[0].link = 8;
      await vi.waitFor(() => expect(cfg.disabled).toBe(false));
      hiresFix.widgets[0].value = "pixel";
      await vi.waitFor(() => expect(cfg.disabled).toBe(true));
      noiseControl.inputs[0].link = null;
      await vi.waitFor(() => expect(cfg.disabled).toBe(true));
    } finally {
      wrapper.unmount();
    }
  });
});

/**
 * Eta / Bongmath grayout. The verdict comes from the backend
 * (`GET /fil_design_imagemind/sampler_options`), the only place that knows
 * which installed samplers actually read the options — the panel must gray
 * the widgets out for samplers that would ignore them, and fail-open (stay
 * enabled) when the server cannot answer.
 *
 * `vi.resetModules()` before every test: the panel caches the fetch promise
 * at MODULE level (ten nodes on a graph fetch once), so a fresh module per
 * test is the only way to control what that one fetch returns.
 */
describe("KSamplerPanel.vue eta/bongmath grayout", () => {
  // tests/setup.ts installs a global `api.fetchApi` that answers `{}` to
  // everything — client.ts prefers it over window.fetch, so the stub has to
  // replace `api`, not `fetch`.
  function stubSamplerOptions(payload: unknown) {
    vi.stubGlobal("api", {
      apiURL: (route: string) => route,
      fetchApi: vi.fn(async () => new Response(JSON.stringify(payload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })),
    });
  }

  async function mountPanel(nodeState: Record<string, unknown>, node?: unknown) {
    const { default: FreshPanel } = await import("@/components/nodes/KSamplerPanel.vue");
    const state = makeState({ nodeState, node });
    (state.ui as Record<string, unknown>).collapsed_advanced = false;
    const wrapper = mount(FreshPanel, { props: { state: state as never } });
    await flushPromises();
    await nextTick();
    return { wrapper, state };
  }

  function etaInput(wrapper: ReturnType<typeof mount>) {
    return wrapper.get('input[aria-label$="Eta"]').element as HTMLInputElement;
  }
  function bongmathSwitch(wrapper: ReturnType<typeof mount>) {
    return wrapper.find("button.fil-w-switch").element as HTMLButtonElement;
  }

  beforeEach(() => {
    vi.resetModules();
    setActivePinia(createPinia());
  });

  it("grays eta and bongmath out for samplers that ignore them", async () => {
    stubSamplerOptions({ eta: ["euler_ancestral", "dpmpp_sde"], bongmath: ["rk_beta"] });
    const { wrapper } = await mountPanel({ sampler_name: "euler" });
    expect(etaInput(wrapper).disabled).toBe(true);
    expect(bongmathSwitch(wrapper).disabled).toBe(true);
  });

  it("keeps both widgets live for samplers that read them", async () => {
    stubSamplerOptions({ eta: ["euler_ancestral", "rk_beta"], bongmath: ["rk_beta"] });
    const { wrapper } = await mountPanel({ sampler_name: "rk_beta" });
    expect(etaInput(wrapper).disabled).toBe(false);
    expect(bongmathSwitch(wrapper).disabled).toBe(false);
  });

  it("uses the runtime sampler name when the selection comes over a wire", async () => {
    stubSamplerOptions({ eta: ["linear/euler"], bongmath: ["rk_beta"] });
    const node = { ...nodeWithSamplers(["euler"]), inputs: [{ name: "sampler_name", widget: {}, link: 7 }] };
    const { wrapper } = await mountPanel({ sampler_name: "euler" }, node);
    expect(etaInput(wrapper).disabled).toBe(false);
    expect(bongmathSwitch(wrapper).disabled).toBe(false);
  });

  it("reacts when the sampler selection changes", async () => {
    stubSamplerOptions({ eta: ["euler_ancestral"], bongmath: ["rk_beta"] });
    const { wrapper, state } = await mountPanel({ sampler_name: "euler_ancestral" });
    expect(etaInput(wrapper).disabled).toBe(false);
    state.nodeState.sampler_name = "dpmpp_2m";
    await nextTick();
    expect(etaInput(wrapper).disabled).toBe(true);
  });

  it("fails open when the route is unreachable — widgets stay editable", async () => {
    vi.stubGlobal("api", {
      apiURL: (route: string) => route,
      fetchApi: vi.fn(async () => { throw new Error("server gone"); }),
    });
    const { wrapper } = await mountPanel({ sampler_name: "euler" });
    expect(etaInput(wrapper).disabled).toBe(false);
    expect(bongmathSwitch(wrapper).disabled).toBe(false);
  });
});
