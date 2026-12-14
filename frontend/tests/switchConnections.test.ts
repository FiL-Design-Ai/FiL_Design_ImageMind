import { describe, expect, it, vi } from "vitest";
import { switchNode } from "@/nodes2/nodes/switch";
import type { LGraphLike, LGraphNode, LGraphNodeType } from "@/types/comfy";
import { createNode, slot } from "./fakes/comfyHost";

vi.mock("@/nodes2/domWidgetHost", () => ({
  addFilDomWidget: () => null,
  unmountAllFilWidgets: () => {},
}));

describe("Cyber Switch connections", () => {
  it("uses the current graph link API and resets the socket on disconnect", () => {
    const type = { prototype: {} } as LGraphNodeType;
    switchNode.register(type, { name: "FiLSignalSwitch" } as never);
    const origin = createNode({ id: 2, outputs: [slot("IMAGE", "IMAGE")] }) as unknown as LGraphNode;
    const target = createNode({
      comfyClass: "FiLSignalSwitch",
      inputs: [slot("input", "*", 7)],
      outputs: [slot("output", "*")],
    }) as unknown as LGraphNode;
    target.graph = {
      getLink: (id: number) => id === 7 ? { origin_id: 2, origin_slot: 0 } : null,
      getNodeById: () => origin,
    } as LGraphLike;

    type.prototype.onConnectionsChange?.call(target);
    expect(target.outputs?.[0]).toMatchObject({ type: "IMAGE", label: "image" });
    expect(target.inputs?.[0].label).toBe("image");

    target.inputs![0].link = null;
    type.prototype.onConnectionsChange?.call(target);
    expect(target.outputs?.[0]).toMatchObject({ type: "*", label: "output" });
    expect(target.inputs?.[0].label).toBe("input");
  });
});
