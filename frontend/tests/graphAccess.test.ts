import { describe, expect, it } from "vitest";
import { graphLink, inputConnected, inputLinkId, outputConnected, outputLinkIds } from "@/nodes2/graphAccess";
import { updateImageSlotVisibility } from "@/nodes2/nodes/style_mixer";

function slot(name: string) {
  return {
    name,
    get link(): never { throw new Error("legacy input read"); },
    set link(_value: unknown) { throw new Error("legacy input write"); },
    get links(): never { throw new Error("legacy output read"); },
  };
}

describe("LiteGraph slot access", () => {
  it("uses live APIs even for disconnected slots and an unattached node", () => {
    const n = {
      inputs: [slot("a"), slot("b")], outputs: [slot("result")],
      graph: { links: new Map([[0, { id: 0, origin_id: 7, origin_slot: 0 }]]) },
      id: 7,
      getInputLink: (i: number) => i ? null : { id: 0 },
      isInputConnected: (i: number) => i === 0,
      isOutputConnected: () => true,
    };
    expect(inputLinkId(n, "a")).toBe(0);
    expect(inputLinkId(n, n.inputs[1])).toBeNull();
    expect(inputConnected(n, 1)).toBe(false);
    expect(inputConnected(n, "missing")).toBe(false);
    expect(outputConnected(n, 0)).toBe(true);
    expect(outputLinkIds(n, 0)).toEqual([0]);
    expect(graphLink(n.graph, 0)?.origin_id).toBe(7);
    const detached = { ...n, graph: null, getInputLink() { throw Error(); } };
    expect(inputLinkId(detached, 0)).toBeNull();
  });

  it("reads a subgraph's external wire instead of resolving its inner output", () => {
    const node = {
      inputs: [{ name: "value", toJSON: () => ({ link: 8 }) }],
      graph: {}, isSubgraphNode: () => true, getInputLink: () => ({ id: 21 }),
    };
    expect(inputLinkId(node, 0)).toBe(8);
  });

  it("uses the current slot instances and keeps image 4 wired when image 2 disappears", () => {
    const names = ["config", "image_1", "image_2", "image_3", "image_4"];
    const node = {
      inputs: names.map(slot), graph: { links: new Map([[9, { target_slot: 4 }]]) },
      getInputLink(i: number) { return this.inputs[i]?.name === "image_4" ? { id: 9 } : null; },
    };
    updateImageSlotVisibility(node);
    const fresh = slot("image_4");
    node.inputs = [...names.slice(0, 3).map(slot), fresh];
    updateImageSlotVisibility(node);
    expect(node.inputs.at(-1)).toBe(fresh);
    expect(node.graph.links.get(9)?.target_slot).toBe(node.inputs.indexOf(fresh));
  });
});
