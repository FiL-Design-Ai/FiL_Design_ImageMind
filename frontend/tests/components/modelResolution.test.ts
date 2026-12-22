import { describe, expect, it } from "vitest";
import { reactive, nextTick } from "vue";
import { mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import ModelResolution from "@/components/nodes/ModelResolution.vue";
import profiles from "../../../data/modelResolutionProfiles.json";

function setup(profile: keyof typeof profiles) {
  const state = reactive({
    nodeState: { profile, aspect_ratio: "1:1", megapixels: profiles[profile].default_mp },
    ui: {},
  });
  const wrapper = mount(ModelResolution, { props: { state }, global: { plugins: [createPinia()] } });
  return { wrapper, node: state.nodeState };
}

describe("Model Resolution", () => {
  it("keeps the minimum and five Ideogram presets selectable", async () => {
    const { wrapper, node } = setup("ideogram_4_6_dev");
    const slider = wrapper.get<HTMLInputElement>(".slider");
    await slider.setValue("0.0625");
    expect(node.megapixels).toBe(0.0625);
    expect(wrapper.get("output").text()).toBe("256 × 256");
    const buttons = wrapper.findAll(".quick button");
    expect(buttons).toHaveLength(5);
    for (const [i, side] of [1024, 1536, 2048, 3072, 4096].entries()) {
      await buttons[i]!.trigger("click");
      expect(wrapper.get("output").text()).toBe(`${side} × ${side}`);
      expect(slider.element.valueAsNumber).toBe(node.megapixels);
    }
    node.aspect_ratio = "6:1";
    await nextTick();
    expect(wrapper.get("output").text()).toBe("8160 × 1360");
    await wrapper.get(".target input").setValue("0.0625");
    expect(wrapper.get("output").text()).toBe("1536 × 256");
    node.aspect_ratio = "1:7";
    await nextTick();
    expect(wrapper.find("output").exists()).toBe(false);
    wrapper.unmount();
  });

  it.each(Object.keys(profiles) as (keyof typeof profiles)[])("previews every quick size for %s", async profile => {
    const { wrapper, node } = setup(profile);
    const p = profiles[profile];
    node.aspect_ratio = "9:21";
    await nextTick();
    for (const [i, button] of wrapper.findAll(".quick button").entries()) {
      await button.trigger("click");
      expect(node.megapixels).toBe(p.quick_mp[i]);
      const sides = wrapper.get("output").text().split(" × ").map(Number);
      expect(sides).toHaveLength(2);
      for (const side of sides) {
        expect(side % p.multiple).toBe(0);
        expect(side).toBeGreaterThanOrEqual(p.min_side);
        expect(side).toBeLessThanOrEqual(p.max_side);
      }
    }
    wrapper.unmount();
  });
});
