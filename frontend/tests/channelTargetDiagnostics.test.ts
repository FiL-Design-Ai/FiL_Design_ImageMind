import { describe, expect, it } from "vitest";
import { createGraph, createNode, slot, widgetSlot } from "./fakes/comfyHost";
import { blockInput, channelTargets, planWireless, subscribeInput } from "@/nodes2/wireless";

function scene(inputs = [slot("model", "MODEL")]) {
  const source = createNode({ id: 1, outputs: [slot("MODEL", "MODEL")] });
  const channel = createNode({ id: 2, comfyClass: "FiLChannel", inputs: [slot("value.value0", "*")] });
  const receiver = createNode({ id: 3, inputs });
  const graph = createGraph([source, channel, receiver]);
  source.connect!(0, channel, 0);
  const targets = () => {
    const plan = planWireless(graph);
    return channelTargets(graph, plan, plan.channels[0]);
  };
  return { source, receiver, graph, targets };
}

describe("channel target diagnostics", () => {
  it("distinguishes automatic assignment from a saved manual assignment", () => {
    const s = scene();
    expect(s.targets()[0].assignment).toBe("automatic");
    subscribeInput(s.receiver, "model", "MODEL");
    expect(s.targets()[0].assignment).toBe("explicit");
  });

  it("explains ambiguous sibling inputs without selecting one", () => {
    const s = scene([slot("a", "MODEL"), slot("b", "MODEL")]);
    expect(s.targets()).toMatchObject([
      { checked: false, disabled: false, unassignedReason: "ambiguous", candidateChannels: ["MODEL"] },
      { checked: false, disabled: false, unassignedReason: "ambiguous", candidateChannels: ["MODEL"] },
    ]);
  });

  it("distinguishes an explicit block from unresolved ambiguity", () => {
    const s = scene([slot("a", "MODEL"), slot("b", "MODEL")]);
    blockInput(s.receiver, "a", "MODEL");
    expect(s.targets()[0].unassignedReason).toBe("blocked");
  });

  it("explains name protection for widget fields and permits explicit selection", () => {
    const s = scene([widgetSlot("steps", "MODEL")]);
    expect(s.targets()[0]).toMatchObject({ checked: false, disabled: false, unassignedReason: "nameMismatch" });
    subscribeInput(s.receiver, "steps", "MODEL");
    expect(s.targets()[0]).toMatchObject({ checked: true, assignment: "explicit" });
  });

  it("keeps a saved incompatible subscription visible but never offers a connection", () => {
    const s = scene([slot("model", "CLIP"), slot("unrelated", "STRING")]);
    expect(s.targets()).toEqual([]);
    subscribeInput(s.receiver, "model", "MODEL");
    expect(s.targets()).toMatchObject([{ inputName: "model", inputType: "CLIP", state: "typeMismatch", disabled: true, checked: false }]);
    expect(planWireless(s.graph).resolution.links).toEqual([]);
  });

  it("preserves real-wire priority", () => {
    const s = scene();
    s.source.connect!(0, s.receiver, 0);
    expect(s.targets()[0]).toMatchObject({ state: "wired", checked: false, disabled: true });
  });
});
