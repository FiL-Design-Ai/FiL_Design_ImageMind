import { describe, it, expect, beforeEach } from "vitest";
import { reactive, nextTick } from "vue";
import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import ShowAnyPanel from "@/components/nodes/ShowAnyPanel.vue";

function makeState(
  nodeState: Record<string, unknown> = {},
  ui: Record<string, unknown> = {},
  inputs: { name: string; link: number | null }[] = [],
) {
  const raw = {
    nodeState: { text: "", ...nodeState },
    initialValues: { text: "" },
    ui: { ...ui },
  };
  Object.defineProperty(raw, "node", { value: { inputs }, enumerable: false, configurable: true });
  return reactive(raw);
}

describe("ShowAnyPanel.vue", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("renders text when unwired", () => {
    const state = makeState({ text: "cyberpunk prompt" });
    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    expect(wrapper.find("textarea").element.value).toBe("cyberpunk prompt");
    expect(wrapper.find(".fil-sa-header").exists()).toBe(false);
  });

  it("shows image preview and resolution footer when ui.images is populated", async () => {
    const state = makeState(
      {},
      {
        text: "Resolution: 1680 × 944 px (RGB)",
        images: [{ filename: "test.png", subfolder: "", type: "temp" }],
        data_type: "IMAGE",
      },
      [{ name: "source", link: 1 }],
    );

    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    await nextTick();
    expect(wrapper.find(".fil-sa-img").exists()).toBe(true);
    expect(wrapper.find(".fil-sa-header").exists()).toBe(false);
    expect(wrapper.find(".fil-sa-img-footer").exists()).toBe(true);
    expect(wrapper.find(".fil-sa-img-footer").text()).toContain("1680 × 944");
  });

  it("updates text reactively", async () => {
    const state = makeState({ text: "initial" });
    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    expect(wrapper.find("textarea").element.value).toBe("initial");

    state.nodeState.text = "updated prompt";
    await nextTick();

    expect(wrapper.find("textarea").element.value).toBe("updated prompt");
  });

  it("renders linked textarea with clean toolbar (copy only) when source is linked", async () => {
    const state = makeState({ text: "manual fallback" }, { text: "inspected string data" }, [{ name: "source", link: 42 }]);
    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    await nextTick();
    const textarea = wrapper.find("textarea");
    expect(textarea.exists()).toBe(true);
    expect(textarea.element.value).toBe("inspected string data");
    expect(textarea.classes()).toContain("is-linked");
    expect(textarea.attributes("readonly")).toBeDefined();

    // Toolbar check: only copy button exists, paste and clear are hidden
    const toolBtns = wrapper.findAll(".fil-w-tool-btn");
    expect(toolBtns.length).toBe(1);
  });

  it("renders linked textarea when text slot is linked directly", async () => {
    const state = makeState({}, { text: "direct text connection" }, [
      { name: "source", link: null },
      { name: "text", link: 99 },
    ]);
    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    await nextTick();
    const textarea = wrapper.find("textarea");
    expect(textarea.exists()).toBe(true);
    expect(textarea.element.value).toBe("direct text connection");
    expect(textarea.classes()).toContain("is-linked");
    expect(textarea.attributes("readonly")).toBeDefined();
  });

  it("allows toggling between image preview and tensor info metadata", async () => {
    const state = makeState(
      {},
      {
        text: "Resolution: 1024 × 1024 px (RGB)\nDtype: torch.float32",
        images: [{ filename: "tensor.png", subfolder: "", type: "temp" }],
        data_type: "IMAGE",
      },
      [{ name: "source", link: 1 }],
    );
    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    await nextTick();
    expect(wrapper.find(".fil-sa-img").exists()).toBe(true);
    expect(wrapper.find(".fil-sa-text-container").exists()).toBe(false);

    // Find the toggle info button in the image toolbar (first tool-btn)
    const toggleBtn = wrapper.find(".fil-sa-tool-btn");
    expect(toggleBtn.exists()).toBe(true);
    await toggleBtn.trigger("click");

    // Now text container should be visible with metadata
    expect(wrapper.find(".fil-sa-text-container").exists()).toBe(true);
    expect(wrapper.find(".fil-sa-img").exists()).toBe(false);
    expect(wrapper.find("textarea").element.value).toContain("Resolution: 1024 × 1024 px");

    // Click back button to return to image preview
    const backBtn = wrapper.find(".fil-sa-back-btn");
    expect(backBtn.exists()).toBe(true);
    await backBtn.trigger("click");

    expect(wrapper.find(".fil-sa-img").exists()).toBe(true);
    expect(wrapper.find(".fil-sa-text-container").exists()).toBe(false);
  });

  it("navigates batch previews with a clamped position and one active frame", async () => {
    const state = makeState({}, {
      images: [
        { filename: "first.png", subfolder: "", type: "temp" },
        { filename: "second.png", subfolder: "", type: "temp" },
      ],
    }, [{ name: "source", link: 1 }]);
    const wrapper = mount(ShowAnyPanel, { props: { state: state as never } });
    await nextTick();

    const previous = wrapper.get('button[aria-label="Previous frame"]');
    const next = wrapper.get('button[aria-label="Next frame"]');
    expect(previous.attributes("disabled")).toBeDefined();
    expect(wrapper.get(".fil-sa-img").attributes("src")).toContain("first.png");
    await next.trigger("click");
    expect(wrapper.get(".fil-sa-img").attributes("src")).toContain("second.png");
    expect(wrapper.get(".fil-sa-frame-position").text()).toBe("2 / 2");
    expect(next.attributes("disabled")).toBeDefined();
    await previous.trigger("click");
    expect(wrapper.get(".fil-sa-img").attributes("src")).toContain("first.png");
  });
});
