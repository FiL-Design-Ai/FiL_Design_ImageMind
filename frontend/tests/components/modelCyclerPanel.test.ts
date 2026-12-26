/**
 * What the Model Cycler panel writes into `model_list` — the one value the
 * backend and the run count are both read from.
 *
 * A row switched off has to leave as a `#` comment: `node_model_cycler.py`
 * skips lines whose first character is `#`, and anything the panel fails to
 * mark stays in the cycle. Reported from a live graph on 2026-08-12: two
 * models with one of them off, and Queue produced two runs.
 *
 * The panel is mounted for real rather than reasoning about its handlers,
 * because the write happens through a chain — toggle -> `toggleItemEnabled`
 * -> `syncToNodeState` -> proxy -> native widget — and every link of it is
 * where the mark could be lost.
 */
import { describe, it, expect, beforeEach, vi } from "vitest";
import { reactive, nextTick } from "vue";
import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import ModelCyclerPanel from "@/components/nodes/ModelCyclerPanel.vue";
import { mockModelHoverImage } from "../fakes/modelHoverImage";

// The panel asks the backend for the installed models on mount; this test is
// about the list the user built, not about the folder scan.
vi.mock("@/api/client", () => ({
  getJson: vi.fn(async () => ({ models: ["modelA.safetensors", "modelB.safetensors"] })),
  postJson: vi.fn(async () => ({ size_bytes: { "Krea2\\modelA.safetensors": 2 ** 34 } })),
}));

interface FakeWidget {
  name: string;
  value: unknown;
}

function makeNode(modelList: string): {
  widgets: FakeWidget[];
  inputs: [];
  properties?: Record<string, unknown>;
} {
  return {
    widgets: [
      { name: "model_list", value: modelList },
      { name: "source_mode", value: "Checkpoints" },
      { name: "reset_token", value: "" },
    ],
    inputs: [],
  };
}

function makeState(node: unknown, modelList: string) {
  const raw = {
    nodeState: { model_list: modelList, source_mode: "Checkpoints" } as Record<string, unknown>,
    initialValues: {},
    ui: {} as Record<string, unknown>,
  };
  Object.defineProperty(raw, "node", { value: node, enumerable: false, configurable: true });
  return reactive(raw);
}

function widgetValue(node: { widgets: FakeWidget[] }, name: string): unknown {
  return node.widgets.find((w) => w.name === name)?.value;
}

describe("ModelCyclerPanel.vue", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("shows local file metadata on the model card and keeps it readable for a disabled model", async () => {
    const list = "# Krea2\\modelA.safetensors\nmodelMissing.safetensors";
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(makeNode(list), list) as never } });
    try {
      await flushPromises();
      const rows = wrapper.findAll(".fil-cycler-row");
      expect(rows[0].classes()).toContain("disabled");
      expect(rows[0].get(".fil-cycler-meta").text()).toBe("01   /   Krea2   /   safetensors   /   16.00 GiB");
      expect(rows[1].get(".fil-cycler-meta").text()).toBe("02   /   Checkpoints   /   safetensors");
    } finally {
      wrapper.unmount();
    }
  });

  it("previews the selected model by hovering over its closed picker", async () => {
    const list = "modelA.safetensors";
    const wrapper = mount(ModelCyclerPanel, {
      attachTo: document.body, props: { state: makeState(makeNode(list), list) as never },
    });
    const image = mockModelHoverImage();
    try {
      await nextTick();
      const trigger = wrapper.get(".fil-cycler-row .fil-combo-trigger");
      await trigger.trigger("mouseenter");
      expect(trigger.attributes("aria-expanded")).toBe("false");
      await vi.waitFor(() => expect(document.querySelector(".fil-combo-hover-img")?.getAttribute("src"))
        .toContain("/model_preview/checkpoints?path=modelA.safetensors"));
      await trigger.trigger("mouseleave");
      expect(document.querySelector(".fil-combo-hover-img")).toBeNull();
    } finally {
      wrapper.unmount();
      image.mockRestore();
    }
  });

  it("previews settings, rolls them back on cancel, and restores applied settings from node properties", async () => {
    const list = "# Krea2\\modelA.safetensors";
    const node = makeNode(list);
    const state = makeState(node, list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: state as never } });
    const settings = () => wrapper.get(".fil-cycler-settings-btn").trigger("click");
    const field = (name: string) => wrapper.get(`.fil-cycler-preferences [name="${name}"]`);
    try {
      await flushPromises();
      await settings();
      await field("view").setValue("compact");
      await field("showSize").setValue(false);
      expect(wrapper.get(".fil-cycler-row").classes()).toContain("is-compact");
      expect(wrapper.get(".fil-cycler-meta").text()).not.toContain("16.00 GiB");
      await wrapper.get(".fil-cycler-settings-cancel").trigger("click");
      expect(wrapper.get(".fil-cycler-row").classes()).not.toContain("is-compact");
      expect(wrapper.get(".fil-cycler-meta").text()).toContain("16.00 GiB");
      expect(node.properties?.filModelCyclerPreferences).toBeUndefined();

      await settings();
      await field("view").setValue("compact");
      await field("showSize").setValue(false);
      await field("showFolder").setValue(false);
      await field("thumb").setValue("72");
      await field("zoom").setValue("off");
      await wrapper.get(".fil-cycler-preferences").trigger("submit");
      expect(node.properties?.filModelCyclerPreferences).toMatchObject({
        view: "compact", showSize: false, showFolder: false, thumb: 72, zoom: "off",
      });
      expect(wrapper.get(".fil-cycler-meta").text()).toBe("01   /   safetensors");
      expect(wrapper.get(".fil-cycler-row").attributes("style")).toContain("--cycler-thumb: 48px");
      expect(wrapper.get(".studio-art").attributes("disabled")).toBeDefined();
    } finally {
      wrapper.unmount();
    }

    const reloaded = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    try {
      await flushPromises();
      expect(reloaded.get(".fil-cycler-row").classes()).toContain("is-compact");
      expect(reloaded.get(".fil-cycler-meta").text()).toBe("01   /   safetensors");
    } finally {
      reloaded.unmount();
    }
  });

  it("comments out a row the user switches off, in the state and on the widget", async () => {
    const list = "modelA.safetensors\nmodelB.safetensors";
    const node = makeNode(list);
    const state = makeState(node, list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: state as never } });
    await nextTick();

    const rows = wrapper.findAll(".fil-cycler-row");
    expect(rows).toHaveLength(2);

    // The switch itself, not the `.fil-w-toggle` wrapper around it — a click
    // on the wrapper does nothing, and would leave `model_list` untouched for
    // a reason that has nothing to do with what is under test.
    await rows[1].find("button[role='switch']").trigger("click");
    await nextTick();

    // Proof the click landed before anything is concluded from the value.
    expect(wrapper.findAll(".fil-cycler-row")[1].classes()).toContain("disabled");

    expect(state.nodeState.model_list).toBe("modelA.safetensors\n# modelB.safetensors");
    expect(widgetValue(node, "model_list")).toBe("modelA.safetensors\n# modelB.safetensors");
  });

  it("counts only the rows that are still on when it says how many runs it takes", async () => {
    const list = "modelA.safetensors\n# modelB.safetensors";
    const node = makeNode(list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    expect(wrapper.find(".fil-cycler-queue-btn").text()).toContain("(1)");
  });

  it("disables Run All for an explicitly cleared queue and resets without queueing", async () => {
    const list = "modelA.safetensors";
    const node = makeNode(list);
    const state = makeState(node, list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: state as never } });
    await wrapper.find(".fil-cycler-reset-btn").trigger("click");
    const first = widgetValue(node, "reset_token");
    expect(first).toBeTruthy();
    await wrapper.find(".fil-cycler-reset-btn").trigger("click");
    expect(widgetValue(node, "reset_token")).not.toBe(first);
    await wrapper.find('[title="Remove every model from the queue"]').trigger("click");
    expect(widgetValue(node, "model_list")).toBe("#");
    expect(wrapper.find(".fil-cycler-queue-btn").attributes("disabled")).toBeDefined();
  });

  it("shows which model the last run used, once the node reports it", async () => {
    const list = [
      "modelA.safetensors",
      "# missing.safetensors",
      "folder\\modelB.safetensors",
      "other\\modelB.safetensors",
      "modelC.safetensors",
    ].join("\n");
    const node = makeNode(list);
    const state = makeState(node, list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: state as never } });
    await nextTick();

    try {
      expect(wrapper.find(".fil-cycler-now").exists()).toBe(false);
      expect(wrapper.find(".is-last-run").exists()).toBe(false);

      const reportRun = state.ui.onCycleRun as (r: unknown) => void;
      reportRun({
        position: 2,
        total: 4,
        model_name: "folder/modelB.safetensors",
        clean_name: "modelB",
      });
      await nextTick();

      expect(wrapper.get(".fil-cycler-now").text()).toContain("Last run");
      expect(wrapper.get(".fil-cycler-now").text()).toContain("2/4");
      expect(wrapper.get(".fil-cycler-now").text()).toContain("modelB");
      expect(wrapper.findAll(".is-last-run")).toHaveLength(1);
      expect(wrapper.findAll(".fil-cycler-row")[2].classes()).toContain("is-last-run");

      state.nodeState.model_list = list.replace("folder\\modelB.safetensors", "replacement.safetensors");
      await nextTick();
      expect(wrapper.find(".is-last-run").exists()).toBe(false);
      expect(wrapper.get(".fil-cycler-now").text()).toContain("modelB");

      await wrapper.get(".fil-cycler-reset-btn").trigger("click");
      expect(wrapper.find(".fil-cycler-now").exists()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });

  it("picks up a run that finished before it was mounted", async () => {
    const list = "modelA.safetensors\nmodelB.safetensors";
    const node = makeNode(list) as ReturnType<typeof makeNode> & { _filCyclerLastRun?: unknown };
    node._filCyclerLastRun = {
      position: 1,
      total: 2,
      model_name: "modelA.safetensors",
      clean_name: "modelA",
    };
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    expect(wrapper.find(".fil-cycler-now").text()).toContain("1/2");
  });

  it("carries the whole toolbar the design draws, one question per line", async () => {
    const list = "modelA.safetensors";
    const wrapper = mount(ModelCyclerPanel, {
      props: { state: makeState(makeNode(list), list) as never },
    });
    await nextTick();

    const lines = wrapper.findAll(".fil-cycler-actions-bar .fil-band-line");
    expect(lines).toHaveLength(3);

    // Where the models come from, and re-reading the folder, on the first line.
    expect(lines[0].find(".fil-band-source").exists()).toBe(true);
    expect(lines[0].find(".fil-refresh-models-btn").exists()).toBe(true);

    // How the list is ordered, how the cycle walks it, and emptying it.
    expect(lines[1].find(".fil-sort-select-wrap").exists()).toBe(true);
    expect(lines[1].find(".fil-cycler-mode-select").exists()).toBe(true);
    expect(lines[1].text()).toContain("Clear");
    expect(wrapper.find(".fil-actions-more").exists()).toBe(false);
    expect(wrapper.text(), "presets are gone from the node").not.toContain("Preset");

    // Adding, filling from the folder, the count and running the lot share the
    // last line.
    expect(lines[2].find(".fil-band-add").text()).toContain("Add Model");
    expect(lines[2].text()).toContain("Add All");
    expect(lines[2].find(".fil-stack-count").text().replace(/\s+/g, "")).toBe("1/1");
    expect(lines[2].find(".fil-cycler-queue-btn").text()).toContain("Run All");
  });

  it("counts the rows that are on, and flips them all", async () => {
    const list = "modelA.safetensors\n# modelB.safetensors";
    const node = makeNode(list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const count = wrapper.find(".fil-stack-count");
    expect(count.text().replace(/\s+/g, "")).toBe("1/2");

    // Not everything is on, so the first click turns the rest on rather than
    // switching off the one that was.
    await count.trigger("click");
    expect(count.text().replace(/\s+/g, "")).toBe("2/2");
    expect(widgetValue(node, "model_list")).toBe("modelA.safetensors\nmodelB.safetensors");

    await count.trigger("click");
    expect(count.text().replace(/\s+/g, "")).toBe("0/2");
  });

  it("shows the file's own name, and keeps the path where it matters", async () => {
    const list = "SDXL/Realism/juggernaut_v9.safetensors";
    const node = makeNode(list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const shown = wrapper.find(".fil-cycler-select-wrap");
    expect(shown.text()).toContain("juggernaut_v9");
    expect(shown.text(), "the folders are back in the row").not.toContain("SDXL");
    expect(shown.text(), "the extension is back in the row").not.toContain(".safetensors");

    // The full path is one hover away, and untouched in what the node runs.
    expect(shown.attributes("title")).toBe("SDXL/Realism/juggernaut_v9.safetensors");
    expect(widgetValue(node, "model_list")).toBe("SDXL/Realism/juggernaut_v9.safetensors");
  });

  it("gives a row its own menu on right-click, and it rewrites the queue", async () => {
    const list = "modelA.safetensors\nmodelB.safetensors";
    const node = makeNode(list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    await wrapper.findAll(".fil-cycler-row")[0].trigger("contextmenu");
    await nextTick();

    const labels = wrapper
      .findAll(".fil-row-menu button")
      .map((b) => b.text())
      .join(" ");
    for (const wanted of ["Model information", "Move up", "Move down", "Duplicate", "Disable", "Remove"]) {
      expect(labels, `"${wanted}" is missing from the row menu`).toContain(wanted);
    }

    // The cross is gone from the row itself; removing happens here now.
    expect(wrapper.find(".fil-cycler-remove-btn").exists()).toBe(false);
    await wrapper.findAll(".fil-row-menu button").find((b) => b.text().includes("Move down"))!
      .trigger("click");
    await nextTick();

    expect(widgetValue(node, "model_list")).toBe("modelB.safetensors\nmodelA.safetensors");
    expect(wrapper.find(".fil-row-menu").exists(), "the menu stayed open after acting").toBe(false);
  });

  /**
   * The ⓘ crosses three files now — the row emits, the panel looks the model
   * up by index, the dialog renders what came back. A wiring test, because
   * every one of those hand-offs is somewhere the name could go missing.
   */
  it("opens the info dialog on the model the row is actually showing", async () => {
    const list = "modelA.safetensors\nSDXL/Realism/juggernaut_v9.safetensors";
    const node = makeNode(list);
    const wrapper = mount(ModelCyclerPanel, {
      props: { state: makeState(node, list) as never },
      attachTo: document.body,
    });
    await nextTick();

    await wrapper.findAll(".fil-cycler-row")[1].find(".fil-row-info-btn").trigger("click");
    await nextTick();

    // The dialog is teleported to the body, so it is read off the document.
    const dialog = document.querySelector(".fil-modal-backdrop")!;
    expect(dialog, "the info dialog never opened").toBeTruthy();
    expect(dialog.textContent).toContain("juggernaut_v9");
    // Position is counted in the queue, not in whatever the dialog was handed.
    expect(dialog.textContent).toContain("#2 of 2");

    wrapper.unmount();
    document.body.innerHTML = "";
  });

  it("picks up a queue that arrives after it mounted", async () => {
    // Reported from a live graph: switching between two open workflows emptied
    // the list. On a switch the node is built and its panel mounted before
    // `onConfigure` restores the saved widget values, so the panel reads an
    // empty `model_list` — and used to never hear that the real one landed a
    // moment later.
    const node = makeNode("");
    const state = makeState(node, "");
    const wrapper = mount(ModelCyclerPanel, { props: { state: state as never } });
    await nextTick();
    expect(wrapper.findAll(".fil-cycler-row")).toHaveLength(0);

    state.nodeState.model_list = "modelA.safetensors\n# modelB.safetensors";
    await nextTick();

    const rows = wrapper.findAll(".fil-cycler-row");
    expect(rows, "the queue never followed the value it is drawn from").toHaveLength(2);
    expect(rows[1].classes()).toContain("disabled");
  });

  it("reads a row back as off when the workflow is reloaded", async () => {
    const list = "modelA.safetensors\n# modelB.safetensors";
    const node = makeNode(list);
    const wrapper = mount(ModelCyclerPanel, { props: { state: makeState(node, list) as never } });
    await nextTick();

    const rows = wrapper.findAll(".fil-cycler-row");
    expect(rows).toHaveLength(2);
    expect(rows[1].classes()).toContain("disabled");
    // The `#` is bookkeeping, not part of the model's name.
    expect(rows[1].text()).not.toContain("#");
  });
});
