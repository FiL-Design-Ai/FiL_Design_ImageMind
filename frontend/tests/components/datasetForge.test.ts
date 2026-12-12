import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reactive, nextTick } from "vue";
import { mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import DatasetForgeVue from "@/components/nodes/DatasetForge.vue";
import { datasetSettingsKey, type DatasetState } from "@/nodes2/nodes/dataset";

const imageLink = { name: "image", link: 1 };

function makeState(nodeState: Record<string, unknown> = {}, inputs: Array<{ name: string; link: number | null }> = [imageLink]) {
  const state: DatasetState = {
    nodeState: { ...nodeState },
    initialValues: {},
    ui: {},
    node: { inputs },
    runtime: { queue: vi.fn(async () => {}) },
  };
  return reactive(state);
}

let wrapper: VueWrapper | undefined;

function show(state: DatasetState) {
  wrapper = mount(DatasetForgeVue, { props: { state } });
  return wrapper;
}

function button(label: string) {
  const found = wrapper?.findAll("button").find(item => item.text().includes(label));
  if (!found) throw new Error(`Missing button: ${label}`);
  return found;
}

function textInput(label: string) {
  return wrapper!.get<HTMLInputElement>(`input[aria-label="${label}"]`);
}

beforeEach(() => { setActivePinia(createPinia()); });
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
});

describe("Dataset Forge", () => {
  it("explains the image input and disables actions while disconnected", () => {
    show(makeState({}, []));
    expect(wrapper!.text()).toContain("Load Image (from Folder)");
    expect(button("Check").attributes("disabled")).toBeDefined();
    expect(button("Save").attributes("disabled")).toBeDefined();
  });

  it("can request Check with Auto selected and no provider", async () => {
    const state = makeState();
    show(state);
    await nextTick();
    await button("Check").trigger("click");
    expect(state.runtime?.queue).toHaveBeenCalledWith("check");
    expect(button("Save").attributes("disabled")).toBeDefined();
  });

  it("disables the new actions when the served backend uses the old schema", async () => {
    const state = makeState();
    state.runtime!.backendReady = false;
    show(state);
    await nextTick();
    expect(wrapper!.text()).toContain("Restart ComfyUI");
    expect(button("Check").attributes("disabled")).toBeDefined();
    expect(button("Save").attributes("disabled")).toBeDefined();
  });

  it("shows a real check result and makes Save available until settings change", async () => {
    const state = makeState({ caption_source: "trigger" });
    show(state);
    state.runtime!.result = {
      status: "checked", frames: 3, total: 3, sizes: ["512×512", "640×384", "384×640"],
      path: "output/datasets/my_lora", source: "trigger", write_mode: "append",
      upscaled: 0, missing_captions: 0, manual_count: 0, manual_deferred: false, removed: 0,
    };
    state.runtime!.resultKey = datasetSettingsKey(state);
    await nextTick();

    expect(wrapper!.text()).toContain("Ready to save");
    expect(wrapper!.text()).toContain("640×384");
    expect(wrapper!.text()).toContain("output/datasets/my_lora");
    expect(button("Save images (3)").attributes("disabled")).toBeUndefined();
    await button("Save images (3)").trigger("click");
    expect(state.runtime?.queue).toHaveBeenCalledWith("save");

    await textInput("Dataset name").setValue("new set");
    expect(wrapper!.text()).not.toContain("Ready to save");
    expect(button("Save").attributes("disabled")).toBeDefined();
  });

  it("shows the effective caption source of a legacy workflow and preserves its text when switching", async () => {
    const state = makeState({ captions: "a red car" });
    show(state);
    expect(wrapper!.get<HTMLTextAreaElement>("textarea").element.value).toBe("a red car");
    expect(wrapper!.text()).not.toContain("Connect Provider Loader");

    await button("Auto").trigger("click");
    expect(state.nodeState.caption_source).toBe("auto");
    expect(wrapper!.find("textarea").exists()).toBe(false);
    expect(wrapper!.text()).toContain("Connect Provider Loader");
    await button("Manual").trigger("click");
    expect(wrapper!.get<HTMLTextAreaElement>("textarea").element.value).toBe("a red car");
  });

  it("leaves LLM fields under caption settings and hides them in trigger-only mode", async () => {
    show(makeState());
    expect(wrapper!.text()).not.toContain("Max words");
    await button("Caption settings").trigger("click");
    expect(wrapper!.text()).toContain("Max words");
    await button("Trigger only").trigger("click");
    expect(wrapper!.text()).not.toContain("Caption settings");
    expect(wrapper!.text()).not.toContain("Connect Provider Loader");
  });

  it("displays the Kohya and flat folder previews with sanitized names", async () => {
    show(makeState());
    await nextTick();
    expect(wrapper!.text()).toContain("datasets/my_lora/img/10_concept/");
    await textInput("Dataset name").setValue("My Lora!");
    await button("Format, crop and advanced").trigger("click");
    await textInput("Trigger word").setValue("ohwx");
    await textInput("Class").setValue("woman");
    expect(wrapper!.text()).toContain("datasets/My_Lora/img/10_ohwx woman/");
    await wrapper!.get('[aria-label="Layout"] button:nth-child(2)').trigger("click");
    expect(wrapper!.text()).toContain("datasets/My_Lora/");
    expect(wrapper!.text()).not.toContain("/img/");
  });

  it("retains the ComfyUI Run check mode and shows JPG quality only when applicable", async () => {
    const state = makeState();
    show(state);
    await button("Format, crop and advanced").trigger("click");
    await wrapper!.get('button[role="switch"]').trigger("click");
    expect(state.nodeState.dry_run).toBe(true);
    expect(wrapper!.text()).not.toContain("JPG quality");
    await button("JPG").trigger("click");
    expect(wrapper!.text()).toContain("JPG quality");
  });

  it("locks a wired field and takes its checked destination from execution", async () => {
    show(makeState({}, [imageLink, { name: "dataset_name", link: 2 }]));
    await nextTick();
    expect(textInput("Dataset name").attributes("disabled")).toBeDefined();
    expect(wrapper!.text()).not.toContain("datasets/my_lora");
  });

  it("reacts to the provider link without a polling timer", async () => {
    const config = { name: "config", link: null as number | null };
    const state = makeState({}, [imageLink, config]);
    const interval = vi.spyOn(window, "setInterval");
    try {
      show(state);
      expect(wrapper!.text()).toContain("Connect Provider Loader");
      config.link = 3;
      state.ui.linkVersion = 1;
      await nextTick();
      expect(wrapper!.text()).not.toContain("Connect Provider Loader");
      expect(interval).not.toHaveBeenCalled();
    } finally {
      interval.mockRestore();
    }
  });
});
