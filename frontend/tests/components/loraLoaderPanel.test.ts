/**
 * The LoRA panel's two links to the outside: the stack it writes into
 * `lora_list`, and the trigger words it asks the backend for.
 *
 * Both were broken and neither showed up as an error. The panel read the
 * answer's `trigger_words`, which the API sent as `trained_words` — so the 📋
 * button never appeared and "copy all active triggers" always reported an
 * empty clipboard, on every LoRA, forever. Nothing covered this file at all,
 * which is how a plain key mismatch survived a review.
 */
import { describe, it, expect, beforeEach, vi } from "vitest";
import { reactive, nextTick } from "vue";
import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import LoraLoaderPanel from "@/components/nodes/LoraLoaderPanel.vue";
import { mockModelHoverImage } from "../fakes/modelHoverImage";

import { DEFAULTS } from "@/ui/lora/settings.js";
vi.mock("@/ui/jelly/jelly-sally-motion.js", () => ({createSallyJellyMotion:()=>({setValue(){}, destroy(){}})}));
vi.mock("@/ui/jelly/widget-motion.js",()=>({widgetMotionPreference:()=>({})}));
const getJson = vi.fn();
vi.mock("@/api/client", () => ({
  getJson: (...args: unknown[]) => getJson(...args),
}));

interface FakeWidget {
  name: string;
  value: unknown;
}

function makeNode(loraList: string): { widgets: FakeWidget[]; inputs: [] } {
  return {
    widgets: [
      { name: "lora_list", value: loraList },
      { name: "strength_model", value: 1.0 },
      { name: "strength_clip", value: 1.0 },
    ],
    inputs: [],
  };
}

function makeState(node: unknown, loraList: string) {
  const raw = {
    nodeState: { lora_list: loraList } as Record<string, unknown>,
    initialValues: {},
    ui: {} as Record<string, unknown>,
  };
  Object.defineProperty(raw, "node", { value: node, enumerable: false, configurable: true });
  return reactive(raw);
}

/** Answers whichever endpoint is asked, the way the real backend does. */
function backend(triggers: Record<string, string>) {
  return async (url: string) => {
    if (url.includes("/models_list/")) {
      return { models: Object.keys(triggers) };
    }
    const path = decodeURIComponent(new URL(url, "http://x").searchParams.get("path") ?? "");
    return { trigger_words: triggers[path] ?? "" };
  };
}

describe("LoraLoaderPanel.vue", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    getJson.mockReset();
  });

  it("previews the selected LoRA when hovering over its closed picker", async () => {
    const name = "styles/Night Light.safetensors";
    getJson.mockImplementation(backend({ [name]: "" }));
    const list = `${name}:1.00:1.00`;
    const state = makeState(makeNode(list), list);
    state.ui.loraPreferences = {...DEFAULTS, view:"list",zoom:"hover"};
    const wrapper = mount(LoraLoaderPanel, { attachTo: document.body, props: { state: state as never } });
    const image = mockModelHoverImage();

    try {
      await nextTick();
      await nextTick();
      const trigger = wrapper.get(".fil-cycler-select-wrap .fil-combo-trigger");
      await trigger.trigger("mouseenter");
      expect(trigger.attributes("aria-expanded")).toBe("false");
      await vi.waitFor(() => expect(document.querySelector(".fil-combo-hover-img")?.getAttribute("src")).toBe(
        `/fil_design_imagemind/model_preview/loras?path=${encodeURIComponent(name)}`,
      ));
      await trigger.trigger("mouseleave");
      expect(document.querySelector(".fil-combo-hover-img")).toBeNull();
    } finally {
      wrapper.unmount();
      image.mockRestore();
    }
  });

  it("collects the trigger words of the active rows", async () => {
    const writeText = vi.fn();
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    getJson.mockImplementation(
      backend({ "style_v1.safetensors": "neon glow", "cyber_v2.safetensors": "wet asphalt" }),
    );
    const list = "style_v1.safetensors:0.80:0.80\n# cyber_v2.safetensors:1.00:1.00";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });

    await nextTick();
    await nextTick();
    await nextTick();

    const copyAll = wrapper
      .findAll(".fil-cycler-actions-bar button")
      .find((b) => b.text().includes("Triggers"))!;
    await copyAll.trigger("click");

    // Only the row that is on, and read under the name the API actually sends.
    expect(
      writeText,
      "nothing reached the clipboard — the panel is reading a field name the API does not send",
    ).toHaveBeenCalledWith("neon glow");
    vi.unstubAllGlobals();
  });

  it("shows the file's own name, and keeps the path where it matters", async () => {
    getJson.mockImplementation(backend({ "Ideogram/Eva/Eva_epoch_10.safetensors": "" }));
    const list = "Ideogram/Eva/Eva_epoch_10.safetensors:1.00:1.00";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });

    await nextTick();
    await nextTick();

    const shown = wrapper.find(".fil-cycler-select-wrap").text();
    expect(shown).toContain("Eva_epoch_10");
    expect(shown, "the folders are back in the row").not.toContain("Ideogram");
    expect(shown, "the extension is back in the row").not.toContain(".safetensors");

    // The full path is one hover away, and untouched in what the node runs.
    expect(wrapper.find(".fil-cycler-select-wrap").attributes("title")).toBe(
      "Ideogram/Eva/Eva_epoch_10.safetensors",
    );
    expect(node.widgets.find((w) => w.name === "lora_list")!.value).toBe(
      "Ideogram/Eva/Eva_epoch_10.safetensors:1.00:1.00",
    );
  });

  it("shows one weight, and both only when the saved row has two", async () => {
    getJson.mockImplementation(backend({}));
    const same = "style_v1.safetensors:0.80:0.80";
    const wrapper = mount(LoraLoaderPanel, {
      props: { state: makeState(makeNode(same), same) as never },
    });
    await nextTick();
    expect(wrapper.findAll(".lora-jelly")).toHaveLength(1);

    const apart = "style_v1.safetensors:0.80:0.40";
    const second = mount(LoraLoaderPanel, {
      props: { state: makeState(makeNode(apart), apart) as never },
    });
    await nextTick();
    expect(
      second.findAll(".lora-jelly"),
      "a row saved with two different weights must open showing both, or the CLIP " +
        "number is applied while nothing on screen says so",
    ).toHaveLength(2);
  });

  it("moves both weights together until they are split", async () => {
    getJson.mockImplementation(backend({}));
    const list = "style_v1.safetensors:0.80:0.80";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    await wrapper.find(".lora-jelly-exact button:last-child").trigger("click");

    expect(node.widgets.find((w) => w.name === "lora_list")!.value).toBe(
      "style_v1.safetensors:0.85:0.85",
    );

    // The separate CLIP weight is asked for from the row's menu now.
    await wrapper.find(".fil-lora-row").trigger("contextmenu");
    await nextTick();
    const splitItem = wrapper
      .findAll(".fil-row-menu button")
      .find((b) => b.text().includes("Separate CLIP weight"))!;
    await splitItem.trigger("click");
    await nextTick();
    const fields = wrapper.findAll(".lora-jelly");
    expect(fields).toHaveLength(2);

    await fields[1].find(".lora-jelly-exact button:first-child").trigger("click");
    expect(node.widgets.find((w) => w.name === "lora_list")!.value).toBe(
      "style_v1.safetensors:0.85:0.80",
    );
  });

  it("preserves a malformed saved strength until that field is edited", async () => {
    getJson.mockImplementation(backend({}));
    const list = "broken.safetensors:0.80:0.25typo\nother.safetensors:1.00:1.00";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const clip = wrapper.find(".fil-weight-cell-clip");
    expect(clip.classes()).toContain("has-invalid-weight");
    await wrapper.findAll('[role="switch"]')[1].trigger("click");
    expect(node.widgets[0].value).toBe("broken.safetensors:0.80:0.25typo\n# other.safetensors:1.00:1.00");

    await clip.find(".lora-jelly-exact button:first-child").trigger("click");
    expect(node.widgets[0].value).toBe("broken.safetensors:0.80:0.75\n# other.safetensors:1.00:1.00");
    expect(clip.classes()).not.toContain("has-invalid-weight");
  });

  it("carries the whole toolbar the design draws, on three lines", async () => {
    getJson.mockImplementation(backend({}));
    const list = "style_v1.safetensors:0.80:0.80";
    const wrapper = mount(LoraLoaderPanel, {
      props: { state: makeState(makeNode(list), list) as never },
    });
    await nextTick();

    const lines = wrapper.findAll(".fil-cycler-actions-bar .fil-band-line");
    expect(lines).toHaveLength(3);

    // Nothing hidden behind a more button any more: at the width the design
    // asks for, every bulk action fits on the strip.
    const labels = wrapper
      .findAll(".fil-cycler-actions-bar button")
      .map((b) => b.text())
      .join(" ");
    // Short labels on the middle three: at 400 the strip between the socket
    // labels is 253px, and the words spelled out need 360. The meaning is on
    // their tooltips.
    for (const wanted of ["Triggers", "1.00", "ON", "OFF", "Clear", "Add LoRA"]) {
      expect(labels, `"${wanted}" is not on the strip`).toContain(wanted);
    }
    expect(wrapper.find(".fil-actions-more").exists()).toBe(false);

    // And the counter keeps its place beside the add button.
    expect(wrapper.find(".fil-stack-count").text().replace(/\s+/g, "")).toBe("1/1");
  });

  it("counts the rows that are on, and flips them all", async () => {
    getJson.mockImplementation(backend({}));
    const list = ["a.safetensors:1.00:1.00", "# b.safetensors:1.00:1.00"].join("\n");
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const count = wrapper.find(".fil-stack-count");
    expect(count.text().replace(/\s+/g, "")).toBe("1/2");

    // Not everything is on, so the first click turns the rest on rather than
    // switching off the one that was.
    await count.trigger("click");
    expect(count.text().replace(/\s+/g, "")).toBe("2/2");
    expect(node.widgets.find((w) => w.name === "lora_list")!.value).toBe(
      ["a.safetensors:1.00:1.00", "b.safetensors:1.00:1.00"].join("\n"),
    );

    await count.trigger("click");
    expect(count.text().replace(/\s+/g, "")).toBe("0/2");
  });

  it("asks about a name once, even when the lookup fails", async () => {
    getJson.mockImplementation(async (url: string) => {
      if (String(url).includes("/models_list/")) return { models: [] };
      throw new Error("backend is down");
    });
    const list = "style_v1.safetensors:0.80:0.80";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });

    await nextTick();
    await nextTick();
    await nextTick();

    // The lookup runs from a deep watcher, so an unrecorded name is asked
    // again on every touch of the list — once per slider frame.
    (wrapper.vm as unknown as { loraItems: Array<{ sm: number }> }).loraItems[0].sm = 0.5;
    await nextTick();
    await nextTick();

    const infoCalls = getJson.mock.calls.filter(([url]) => String(url).includes("model_info"));
    expect(infoCalls).toHaveLength(1);
  });

  it("does not send the model list off to Civitai just for opening", async () => {
    getJson.mockImplementation(backend({ "style_v1.safetensors": "neon glow" }));
    const list = "style_v1.safetensors:0.80:0.80";
    const node = makeNode(list);
    mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });

    await nextTick();
    await nextTick();
    await nextTick();

    // `fetch=1` is what lets the backend hash the file and call out to
    // civitai.com, and it belongs to the info dialog alone.
    for (const [url] of getJson.mock.calls) {
      expect(String(url)).not.toContain("fetch=1");
    }
  });

  it("picks up a list that arrives after it mounted", async () => {
    // Reported from a live graph: switching between two open workflows emptied
    // the stack. On a switch the node is built and its panel mounted before
    // `onConfigure` restores the saved widget values, so the panel reads an
    // empty `lora_list` — and used to never hear that the real one landed a
    // moment later.
    getJson.mockImplementation(backend({}));
    const node = makeNode("");
    const state = makeState(node, "");
    const wrapper = mount(LoraLoaderPanel, { props: { state: state as never } });
    await nextTick();
    expect(wrapper.findAll(".fil-lora-row")).toHaveLength(0);

    // What `onConfigure` does a tick later.
    state.nodeState.lora_list = "style_v1.safetensors:0.80:0.80\n# cyber_v2.safetensors:1.00:1.00";
    await nextTick();

    const rows = wrapper.findAll(".fil-lora-row");
    expect(rows, "the stack never followed the value it is drawn from").toHaveLength(2);
    expect(rows[1].classes()).toContain("disabled");
  });

  it("does not rebuild its rows when the change came from itself", async () => {
    getJson.mockImplementation(backend({}));
    const list = "style_v1.safetensors:0.80:0.80";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const idBefore = (wrapper.vm as unknown as { loraItems: Array<{ id: string }> }).loraItems[0].id;
    await wrapper.find(".lora-jelly-exact button:last-child").trigger("click");
    await nextTick();

    // Re-parsing our own write would hand every row a new id, which throws away
    // what the row is holding — an open picker, a slider mid-drag.
    const idAfter = (wrapper.vm as unknown as { loraItems: Array<{ id: string }> }).loraItems[0].id;
    expect(idAfter).toBe(idBefore);
  });

  it("lets a weight go as far as the node itself accepts", async () => {
    // The sliders were fixed at -3..3 while `node_lora_loader.py` takes
    // -10..10, so a third of the range the node runs could not be reached from
    // the panel at all. The bounds come from the node's own contract now, so
    // the two cannot drift apart again.
    getJson.mockImplementation(backend({}));
    const list = "style_v1.safetensors:0.80:0.80";
    const wrapper = mount(LoraLoaderPanel, {
      props: { state: makeState(makeNode(list), list) as never },
    });
    await nextTick();

    const field = wrapper.get('.lora-jelly-exact input');
    expect(field.attributes('min')).toBe('-10');
    expect(field.attributes('max')).toBe('10');
  });

  it("restores solo and locks across reload, then clears only unlocked rows", async () => {
    getJson.mockImplementation(backend({}));
    const list = "a.safetensors:0.80:0.20\n# b.safetensors:1.00:1.00";
    const node = makeNode(list);
    const state = makeState(node, list);
    let wrapper = mount(LoraLoaderPanel, { props: { state: state as never } });
    await nextTick();
    await wrapper.get(".lock-btn").trigger("click");
    await wrapper.findAll(".solo-btn")[1].trigger("click");
    expect(state.nodeState.lora_list).toBe("# a.safetensors:0.80:0.20\nb.safetensors:1.00:1.00");
    wrapper.unmount();

    const restored = makeState(JSON.parse(JSON.stringify(node)), String(state.nodeState.lora_list));
    wrapper = mount(LoraLoaderPanel, { props: { state: restored as never } });
    await nextTick();
    await wrapper.get(".end-solo").trigger("click");
    expect(restored.nodeState.lora_list).toBe(list);
    expect(wrapper.get(".locked .link-btn").attributes("disabled")).toBeDefined();
    await wrapper.get(".fil-action-link.highlight").trigger("click");
    await wrapper.get(".fil-action-link.danger").trigger("click");
    expect(restored.nodeState.lora_list).toBe("a.safetensors:0.80:0.20");
    wrapper.unmount();
  });

  it("keeps a row's off state through a reload", async () => {
    getJson.mockImplementation(backend({}));
    const list = "style_v1.safetensors:0.80:0.80\n# cyber_v2.safetensors:1.00:1.00";
    const node = makeNode(list);
    const wrapper = mount(LoraLoaderPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const rows = wrapper.findAll(".fil-lora-row");
    expect(rows).toHaveLength(2);
    expect(rows[1].classes()).toContain("disabled");
    expect(rows[1].text()).not.toContain("#");
  });
});
