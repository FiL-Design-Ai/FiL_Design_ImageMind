import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp, createGraph, createNode, slot, widgetSlot } from "./fakes/comfyHost";
import { createWirelessWidgetSync, wirelessDrivenInputs } from "@/nodes2/wireless/widgetLocks";
import { installWirelessOverlay } from "@/nodes2/wireless/overlay";
import { readLinkedInputs } from "@/nodes2/widgetInputSockets";
import { blockInput, subscribeInput } from "@/nodes2/wireless/subscriptions";
import { invalidateWirelessPlan, livePlan } from "@/nodes2/wireless/livePlan";
import { WIRELESS_ENABLED, WIRELESS_SETTINGS } from "@/stores/settings/wirelessSettings";
import type { ComfyApp, LGraphNode } from "@/types/comfy";

afterEach(() => { vi.unstubAllGlobals(); invalidateWirelessPlan(); });

function scene() {
  const source = createNode({ id: 1, comfyClass: "FiLSeed", outputs: [slot("SEED", "INT")] });
  const channel = createNode({ id: 2, comfyClass: "FiLChannel", inputs: [slot("value.value0", "*")] });
  const receiver = createNode({
    id: 3, comfyClass: "KreaTwoStageSampler",
    inputs: ["seed", "stage1_steps", "stage2_steps", "final_width", "final_height", "seed_offset"].map((n) => widgetSlot(n)),
    widgets: ["seed", "control_after_generate", "stage1_steps", "stage2_steps", "final_width", "final_height", "seed_offset"]
      .map((name) => ({ name, type: "number", value: 7, disabled: false })),
  });
  const graph = createGraph([source, channel, receiver]);
  source.connect!(0, channel, 0);
  const app = createApp({ graph });
  app.registerSetting(WIRELESS_ENABLED, true);
  vi.stubGlobal("app", app);
  const sync = createWirelessWidgetSync();
  const linked = () => readLinkedInputs(receiver as unknown as LGraphNode, receiver.inputs.map((s) => s.name));
  const disabled = () => receiver.widgets.filter((w) => (w as { disabled?: boolean }).disabled).map((w) => w.name);
  return { source, channel, receiver, graph, app, sync, linked, disabled };
}

describe("wireless widget ownership", () => {
  it("locks native DOM controls and restores their individual disabled states", () => {
    const s = scene();
    const element = document.createElement("div");
    const editable = document.createElement("textarea");
    const disabled = document.createElement("input");
    disabled.disabled = true;
    editable.readOnly = true;
    element.append(editable, disabled);
    Object.assign(s.receiver.widgets[0], { element });
    s.sync(s.graph);
    expect(editable.disabled).toBe(true);
    expect(disabled.disabled).toBe(true);
    s.sync(null);
    expect(editable.disabled).toBe(false);
    expect(editable.readOnly).toBe(true);
    expect(disabled.disabled).toBe(true);
  });

  it("Two-Stage receives SEED only in seed, locks its field and cycle, and leaves saved values and links intact", () => {
    const s = scene();
    const before = JSON.stringify(s.receiver.widgets.map((w) => w.value));
    expect(livePlan(s.graph).resolution.links.map((l) => s.receiver.inputs[l.target_slot].name)).toEqual(["seed"]);
    s.sync(s.graph);
    expect(s.disabled()).toEqual(["seed", "control_after_generate"]);
    expect(s.linked()).toEqual({ seed: true, stage1_steps: false, stage2_steps: false, final_width: false, final_height: false, seed_offset: false });
    expect(s.receiver.inputs.every((i) => i.link == null)).toBe(true);
    expect(JSON.stringify(s.receiver.widgets.map((w) => w.value))).toBe(before);
  });

  it("unlock follows a block, channel removal, and the global switch", () => {
    const s = scene();
    s.sync(s.graph);
    blockInput(s.receiver, "seed", "SEED");
    invalidateWirelessPlan();
    s.sync(s.graph);
    expect(s.disabled()).toEqual([]);
    expect(s.linked().seed).toBe(false);
    s.receiver.properties = {};
    invalidateWirelessPlan();
    s.sync(s.graph);
    expect(s.disabled()).toContain("seed");
    s.app.setSetting(WIRELESS_ENABLED, false);
    s.sync(s.graph);
    expect(s.disabled()).toEqual([]);
    s.app.setSetting(WIRELESS_ENABLED, true);
    s.sync(s.graph);
    s.channel.inputs[0].link = null;
    s.sync(s.graph);
    expect(s.disabled()).toEqual([]);
  });

  it("an unresolved subscription never locks a local field", () => {
    const s = scene();
    subscribeInput(s.receiver, "seed", "missing");
    invalidateWirelessPlan();
    expect(s.linked().seed).toBe(false);
    expect(wirelessDrivenInputs(s.graph).get(s.receiver)).toBeUndefined();
  });

  it("restores pre-existing disabled state and keeps a physical takeover locked", () => {
    const s = scene();
    (s.receiver.widgets[0] as unknown as { disabled: boolean }).disabled = true;
    s.sync(s.graph);
    s.app.setSetting(WIRELESS_ENABLED, false);
    s.sync(s.graph);
    expect(s.disabled()).toEqual(["seed"]);
    s.app.setSetting(WIRELESS_ENABLED, true);
    s.sync(s.graph);
    s.source.connect!(0, s.receiver, 0);
    s.sync(s.graph);
    expect(s.disabled()).toEqual(["seed", "control_after_generate"]);
  });

  it("clears ComfyUI's computed disabled flag on the seed and its control when the lock lifts", () => {
    // ComfyUI's seed control reads the seed's computedDisabled, which only
    // ComfyUI refreshes on link changes, so a released lock has to reset it.
    const s = scene();
    const [seed, control] = s.receiver.widgets as Array<{ computedDisabled?: boolean }>;
    s.sync(s.graph);
    expect(seed.computedDisabled).toBe(true);
    expect(control.computedDisabled).toBe(true);
    s.app.setSetting(WIRELESS_ENABLED, false);
    s.sync(s.graph);
    expect(seed.computedDisabled).toBe(false);
    expect(control.computedDisabled).toBe(false);
  });

  it("tells a node's panel to re-read its link state only when its driven inputs change", () => {
    // A panel refreshes on DOM changes and linkVersion, neither of which a
    // feed or setting change produces, so the sync has to reach it directly.
    const s = scene();
    const resync = vi.fn();
    (s.receiver as unknown as { _filSyncWidgetSockets?: () => void })._filSyncWidgetSockets = resync;
    s.sync(s.graph);
    expect(resync).toHaveBeenCalledTimes(1);
    s.sync(s.graph);
    expect(resync).toHaveBeenCalledTimes(1);
    s.app.setSetting(WIRELESS_ENABLED, false);
    s.sync(s.graph);
    expect(resync).toHaveBeenCalledTimes(2);
  });

  it("reads published channel markers without walking the graph again", () => {
    const s = scene();
    const node = s.receiver as unknown as LGraphNode;
    const lookup = vi.spyOn(s.graph, "getNodeById");
    expect(readLinkedInputs(node, ["seed"], new Set(["seed"])).seed).toBe(true);
    expect(readLinkedInputs(node, ["seed"], new Set()).seed).toBe(false);
    expect(lookup).not.toHaveBeenCalled();
  });

  it("clears wireless flags on panels from the previous graph", () => {
    const s = scene();
    const receiver = s.receiver as typeof s.receiver & {
      _filWirelessDrivenInputs?: Set<string>;
      _filSyncWidgetSockets?: () => void;
    };
    const resync = vi.fn();
    receiver._filSyncWidgetSockets = resync;
    s.sync(s.graph);
    expect(receiver._filWirelessDrivenInputs?.has("seed")).toBe(true);

    s.sync(createGraph([]));
    expect(receiver._filWirelessDrivenInputs?.size).toBe(0);
    expect(s.disabled()).toEqual([]);
    expect(resync).toHaveBeenCalledTimes(2);
  });

  it("runs the overlay poll only while enabled and immediately reflects a settings change", () => {
    const s = scene();
    const setting = WIRELESS_SETTINGS.find(({ id }) => id === WIRELESS_ENABLED);
    const toggle = (enabled: boolean) => {
      s.app.setSetting(WIRELESS_ENABLED, enabled);
      setting?.onChange?.(enabled, !enabled);
    };
    vi.useFakeTimers();
    try {
      toggle(false);
      installWirelessOverlay(s.app as unknown as ComfyApp);
      expect(vi.getTimerCount()).toBe(0);
      expect(s.disabled()).toEqual([]);

      toggle(true);
      expect(vi.getTimerCount()).toBe(1);
      expect(s.disabled()).toEqual(["seed", "control_after_generate"]);

      s.channel.inputs[0].link = null;
      vi.advanceTimersByTime(250);
      expect(s.disabled()).toEqual([]);
      s.source.connect!(0, s.channel, 0);
      vi.advanceTimersByTime(250);
      expect(s.disabled()).toEqual(["seed", "control_after_generate"]);

      toggle(false);
      expect(vi.getTimerCount()).toBe(0);
      expect(s.disabled()).toEqual([]);
      toggle(true);
      expect(vi.getTimerCount()).toBe(1);
      expect(s.disabled()).toEqual(["seed", "control_after_generate"]);
    } finally {
      window.dispatchEvent(new Event("pagehide"));
      vi.useRealTimers();
    }
  });
});
