import { createPinia, setActivePinia } from "pinia";
import { mount } from "@vue/test-utils";
import { nextTick, reactive } from "vue";
import { expect, it } from "vitest";
import LatentUpscaleProPanel from "@/components/nodes/LatentUpscaleProPanel.vue";

it("makes all potential sizes visible and locks their controls when the mode is linked", async () => {
  setActivePinia(createPinia());
  const inputs = [
    "mode", "upscale_method", "snap_to", "round_mode", "scale_by", "target_width", "target_height", "longest_edge",
  ].map((name, index) => ({ name, link: (index + 1) as number | null }));
  const state = reactive({ nodeState: {}, initialValues: {}, ui: {} as Record<string, unknown>, node: { inputs } });
  const wrapper = mount(LatentUpscaleProPanel, { props: { state } });
  await nextTick();
  expect(wrapper.findAll("select:disabled")).toHaveLength(4);
  expect(wrapper.findAll("input.fil-w-num:disabled")).toHaveLength(4);

  inputs[0].link = null;
  state.ui.linkVersion = 1;
  await nextTick();
  await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
  await nextTick();
  expect(wrapper.findAll("select:disabled")).toHaveLength(3);
  expect(wrapper.findAll("input.fil-w-num:disabled")).toHaveLength(1);
  wrapper.unmount();
});
