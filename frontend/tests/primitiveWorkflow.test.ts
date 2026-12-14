import { describe, expect, it } from "vitest";
import { restorePrimitiveValues } from "@/nodes2/primitiveWorkflow";

const modules = { FiLHighResFix: {} };

function fixture(value: unknown) {
  const source = {
    type: "PrimitiveNode", outputs: [{ links: [0, 7] }],
    widgets_values_named: { denoise: value, control_after_generate: "fixed" },
  };
  const target = {
    type: "FiLHighResFix", inputs: [{ name: "denoise", link: "0" }],
    widgets_values_named: { denoise: 0.56, view: { nodeState: { denoise: 0.56, iterations: 3 } } },
    fil_state: { nodeState: { denoise: 0.56 } },
  };
  const other = {
    type: "FiLHighResFix", inputs: [{ name: "strength", link: 7 }],
    widgets_values_named: { strength: 1 },
  };
  return { source, target, other, nodes: [source, target, other] };
}

describe("connected Primitive workflow restoration", () => {
  it.each([0, false, "", 0.25, "bicubic"])("retains %j in nested graphs and on repeated loads", value => {
    const graph = fixture(value);
    const root = { definitions: { subgraphs: [graph] } };
    restorePrimitiveValues(root, modules);
    restorePrimitiveValues(root, modules);
    expect(graph.source.widgets_values_named).toMatchObject({ value, control_after_generate: "fixed" });
    expect(graph.target.widgets_values_named).toEqual({
      denoise: value, view: { nodeState: { denoise: value, iterations: 3 } },
    });
    expect(graph.target.fil_state.nodeState.denoise).toBe(value);
    expect(graph.other.widgets_values_named.strength).toBe(value);
  });

  it("uses the canonical value even if an old alias is present", () => {
    const graph = fixture(0.7);
    Object.assign(graph.source.widgets_values_named, { value: 0 });
    restorePrimitiveValues(graph, modules);
    expect(graph.target.widgets_values_named.denoise).toBe(0);
  });

  it("leaves foreign targets, unrelated fields and positional workflows alone", () => {
    const graph = fixture(0.2);
    graph.target.type = "OtherPack";
    const positional = { type: "PrimitiveNode", widgets_values: [42], outputs: [{ links: [7] }] };
    const workflow = { nodes: [...graph.nodes, positional] };
    const original = structuredClone(workflow);
    restorePrimitiveValues(workflow, modules);
    expect(workflow).toEqual(original);
  });
});
