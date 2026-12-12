import { describe, it, expect, beforeEach } from "vitest";
import { reactive, nextTick } from "vue";
import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import CinemaRig from "@/components/nodes/CinemaRig.vue";

function makeState(overrides: { nodeState?: Record<string, unknown>; node?: unknown } = {}) {
  const raw = {
    nodeState: { ...overrides.nodeState },
    initialValues: {},
    ui: {} as Record<string, unknown>,
  };
  Object.defineProperty(raw, "node", { value: overrides.node, enumerable: false, configurable: true });
  return reactive(raw);
}

function segByLabel(wrapper: ReturnType<typeof mount>, label: string) {
  const btn = wrapper.findAll("button.fil-w-seg").find((b) => b.text().includes(label));
  if (!btn) throw new Error(`no segmented button containing "${label}"`);
  return btn;
}

function toggleByLabel(wrapper: ReturnType<typeof mount>, label: string) {
  const btn = wrapper.findAll("button.fil-w-switch").find((b) => b.attributes("aria-label") === label);
  if (!btn) throw new Error(`no toggle labeled "${label}"`);
  return btn;
}

function sceneTextarea(wrapper: ReturnType<typeof mount>) {
  const ta = wrapper.findAll("textarea").find((t) => t.attributes("placeholder")?.includes("frame"));
  if (!ta) throw new Error("no scene textarea");
  return ta;
}

function section(wrapper: ReturnType<typeof mount>, title: string) {
  const button = wrapper.findAll("button.fil-w-section").find((item) => item.text().includes(title));
  if (!button) throw new Error(`no section containing "${title}"`);
  return button;
}

describe("CinemaRig.vue", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("keeps the scene editable in Original Shot", () => {
    const wrapper = mount(CinemaRig, { props: { state: makeState() as never } });
    expect(sceneTextarea(wrapper).attributes("disabled")).toBeUndefined();
  });

  it("explains how to route an image edit and restores the scene when switching back", async () => {
    const state = makeState({ nodeState: { scene_prompt: "A boxer in a smoky gym" } });
    const wrapper = mount(CinemaRig, { props: { state: state as never } });
    await segByLabel(wrapper, "Edit image").trigger("click");
    expect(wrapper.find("textarea").exists()).toBe(false);
    expect(wrapper.text()).toContain("Send the reference image and rigged_prompt to your image-editing node");
    expect(wrapper.text()).toContain("Editing instructions");
    await segByLabel(wrapper, "New shot").trigger("click");
    expect(sceneTextarea(wrapper).element.value).toBe("A boxer in a smoky gym");
  });

  it("stores the mode as the raw backend value, not the translated label", async () => {
    const state = makeState();
    const wrapper = mount(CinemaRig, { props: { state: state as never } });
    await segByLabel(wrapper, "Edit image").trigger("click");
    expect(state.nodeState.mode).toBe("Reshoot");
  });

  it("hides the grade picker while grading is off", async () => {
    const state = makeState({ nodeState: { setup_mode: "Custom Hardware", enable_grading: false } });
    const wrapper = mount(CinemaRig, { props: { state: state as never } });
    await section(wrapper, "Color & output").trigger("click");
    expect(wrapper.find("select[aria-label='Grade']").exists()).toBe(false);
  });

  it("reveals the grade picker when grading is switched on", async () => {
    const state = makeState({ nodeState: { setup_mode: "Custom Hardware", enable_grading: false } });
    const wrapper = mount(CinemaRig, { props: { state: state as never } });
    await section(wrapper, "Color & output").trigger("click");
    await toggleByLabel(wrapper, "Color grade").trigger("click");
    await nextTick();
    expect(state.nodeState.enable_grading).toBe(true);
    expect(wrapper.find("select[aria-label='Grade']").exists()).toBe(true);
  });

  it("shows which saved camera values still apply in a named style", async () => {
    const state = makeState({
      nodeState: { director_preset: "Christopher Nolan (IMAX 70mm)", camera: "Sony Venice 2" },
    });
    const wrapper = mount(CinemaRig, { props: { state: state as never } });
    expect(wrapper.text()).toContain("Custom values");
    await section(wrapper, "Camera & lens").trigger("click");
    const camera = wrapper.get<HTMLSelectElement>("select[aria-label='Camera']");
    const focalLength = wrapper.get<HTMLSelectElement>("select[aria-label='Focal length']");
    expect(camera.element.selectedOptions[0].textContent).toBe("Sony Venice 2");
    expect(focalLength.element.selectedOptions[0].textContent).toBe("Style only");
    await segByLabel(wrapper, "Manual").trigger("click");
    expect(state.nodeState.setup_mode).toBe("Custom Hardware");
    expect(camera.element.value).toBe("Sony Venice 2");
    expect(focalLength.element.selectedOptions[0].textContent).toBe("50mm");
  });
});
