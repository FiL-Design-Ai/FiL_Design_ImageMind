import { afterEach, describe, expect, it } from "vitest";
import { createGraph, createNode, slot } from "./fakes/comfyHost";
import { applyWirelessLinks } from "@/nodes2/wireless/applyLinks";
import { invalidateWirelessPlan, livePlan } from "@/nodes2/wireless/livePlan";
import { styleMixerNode } from "@/nodes2/nodes/style_mixer";
import type { ComfyNodeData, LGraphNodeType } from "@/types/comfy";

afterEach(invalidateWirelessPlan);

describe("Channel with dynamic receiver inputs", () => {
  it("finds the second destination by name after the first connection inserts a slot", () => {
    const image = createNode({ id: 1, outputs: [slot("IMAGE", "IMAGE")] });
    const combo = createNode({ id: 2, outputs: [slot("COMBO", "COMBO")] });
    const receiver = createNode({ id: 3, inputs: [slot("image_2", "IMAGE"), slot("fusion_mode", "COMBO")] });
    const graph = createGraph([image, combo, receiver]);
    const connect = image.connect!;
    image.connect = (out, target, index) => {
      const result = connect(out, target, index);
      receiver.inputs.splice(1, 0, slot("image_3", "IMAGE"));
      return result;
    };
    const applied = applyWirelessLinks(graph, [
      { channelName: "image_2", origin_id: 1, origin_slot: 0, target_id: 3, target_slot: 0 },
      { channelName: "fusion_mode", origin_id: 2, origin_slot: 0, target_id: 3, target_slot: 1 },
    ]);
    expect(receiver.inputs[1].link).toBeNull();
    expect(receiver.inputs[2].link).not.toBeNull();
    // Some hosts rebuild concrete slot objects after announcing connections.
    receiver.inputs = receiver.inputs.map((s) => ({ ...s }));
    applied.restore();
    expect(receiver.inputs.every((s) => s.link == null)).toBe(true);
    expect(Object.keys(graph.links)).toHaveLength(0);
  });

  it("invalidates a cached target index when the host changes only its input layout", () => {
    const source = createNode({ id: 1, outputs: [slot("MODEL", "MODEL")] });
    const channel = createNode({ id: 2, comfyClass: "FiLChannel", inputs: [slot("value.value0", "*")] });
    const receiver = createNode({ id: 3, inputs: [slot("model", "MODEL")] });
    const graph = createGraph([source, channel, receiver]);
    source.connect!(0, channel, 0);
    expect(livePlan(graph).resolution.links[0].target_slot).toBe(0);
    receiver.inputs.unshift(slot("image", "IMAGE"));
    expect(livePlan(graph).resolution.links[0].target_slot).toBe(1);
  });

  it("reuses unchanged plans and distinguishes input names containing separators", () => {
    const receiver = createNode({ id: 1, inputs: [slot("name/part", "TYPE")] });
    const graph = createGraph([receiver]);
    const initial = livePlan(graph);
    expect(livePlan(graph)).toBe(initial);
    receiver.inputs[0].name = "name";
    receiver.inputs[0].type = "part/TYPE";
    const renamed = livePlan(graph);
    expect(renamed).not.toBe(initial);
    expect(livePlan(graph)).toBe(renamed);
    receiver.inputs.pop();
    expect(livePlan(graph)).not.toBe(renamed);
  });

  it("Style Mixer does not shrink image slots while a wire is landing on fusion_mode", () => {
    const type = function () {};
    styleMixerNode.register(type as unknown as LGraphNodeType, {} as ComfyNodeData);
    const node = {
      inputs: [slot("config", "FIL_PROVIDER_CONFIG"), slot("image_1", "IMAGE"), slot("image_2", "IMAGE"), slot("image_3", "IMAGE"), slot("fusion_mode", "COMBO"), slot("base_prompt", "STRING")],
      widgets: [], graph: { links: {} },
    };
    const handler = (type.prototype as { onConnectionsChange: (...args: unknown[]) => unknown }).onConnectionsChange;
    handler.call(node, 1, 4, false, null, { name: "fusion_mode" });
    expect(node.inputs[4].name).toBe("fusion_mode");
  });
});
