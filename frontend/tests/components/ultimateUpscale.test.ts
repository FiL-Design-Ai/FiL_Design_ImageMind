import { beforeEach, describe, expect, it, vi } from "vitest";
import { reactive } from "vue";
import { shallowMount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import UltimateUpscale from "@/components/nodes/UltimateUpscalePanel.vue";
import { FilSlider } from "@/components/widgets";
import { ULTIMATE_UPSCALE_SOCKET_INPUTS } from "@/nodes2/nodes/ultimate_upscale";

const { linked } = vi.hoisted(() => ({ linked: new Set<string>() }));
vi.mock("@/composables/useWidgetSockets", () => ({
  useWidgetSockets: () => ({ setFieldEl: () => {}, isLinked: (name: string) => linked.has(name) }),
}));

function makeState(value?: number) {
  return reactive({
    nodeState: value === undefined ? {} : { refine_strength: value },
    initialValues: {},
    ui: {},
    node: { widgets: [{ name: "refine_strength", value: value ?? 1 }] },
  });
}

function mountPanel(value?: number) {
  const state = makeState(value);
  const wrapper = shallowMount(UltimateUpscale, { props: { state: state as never } });
  const slider = wrapper.findAllComponents(FilSlider).find((item) =>
    /Refinement mix|Подмешивание деталей/.test(String(item.props("label"))),
  );
  if (!slider) throw new Error("Refinement mix control missing");
  return { state, wrapper, slider };
}

describe("Ultimate Upscale refinement controls", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    linked.clear();
  });

  it("uses the compatible full mix default for old panel state", () => {
    const { slider, wrapper } = mountPanel();
    expect(slider.props("modelValue")).toBe(1);
    expect(wrapper.find(".fil-uup-mask-hint").text()).toMatch(/refine_mask/);
    wrapper.unmount();
  });

  it("keeps a saved zero mix and updates both panel and native widget", async () => {
    const { state, slider, wrapper } = mountPanel(0);
    expect(slider.props("modelValue")).toBe(0);
    slider.vm.$emit("update:modelValue", 0.35);
    await wrapper.vm.$nextTick();
    expect(state.nodeState.refine_strength).toBe(0.35);
    expect(state.node.widgets[0]?.value).toBe(0.35);
    wrapper.unmount();
  });

  it("exposes the mix socket and disables editing when connected", () => {
    expect(ULTIMATE_UPSCALE_SOCKET_INPUTS).toContain("refine_strength");
    linked.add("refine_strength");
    const { slider, wrapper } = mountPanel(0.4);
    expect(slider.props("disabled")).toBe(true);
    wrapper.unmount();
  });
});
