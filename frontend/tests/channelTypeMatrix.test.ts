import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { createGraph, createNode, slot, widgetSlot } from "./fakes/comfyHost";
import { planWireless } from "@/nodes2/wireless/plan";
import { widgetFeeds } from "@/nodes2/wireless/widgetFeeds";
import { blockInput, subscribeInput } from "@/nodes2/wireless/subscriptions";

const snapshot = process.env.CHANNEL_SCHEMA_FILE;
it.skipIf(!snapshot || !existsSync(snapshot!))("routes every nominal input type in the installed registry and rejects mismatched types", () => {
  const schemas = JSON.parse(readFileSync(snapshot!, "utf8")) as Record<string, { input?: Record<string, Record<string, [unknown, { forceInput?: boolean }?]>> }>;
  let checked = 0;
  const types = new Set<string>();
  for (const [nodeType, schema] of Object.entries(schemas)) {
    for (const group of ["required", "optional"]) {
      for (const [name, spec] of Object.entries(schema.input?.[group] ?? {})) {
        const type = Array.isArray(spec[0]) ? "COMBO" : spec[0];
        if (typeof type !== "string" || type.includes(",") || type === "COMFY_AUTOGROW_V3" || type === "COMFY_DYNAMICCOMBO_V3") continue;
        types.add(type);
        const source = createNode({ id: 1, outputs: [slot(name, type)] });
        const channel = createNode({ id: 2, comfyClass: "FiLChannel", inputs: [slot("value.value0", "*")] });
        channel.inputs[0].label = name;
        const input = ["INT", "FLOAT", "STRING", "BOOLEAN", "COMBO"].includes(type) && !spec[1]?.forceInput
          ? widgetSlot(name, type) : slot(name, type);
        const receiver = createNode({ id: 3, comfyClass: nodeType, inputs: [input] });
        const graph = createGraph([source, channel, receiver]);
        source.connect!(0, channel, 0);
        expect(planWireless(graph).resolution.links, `${nodeType}.${name}: ${type}`).toHaveLength(1);
        receiver.inputs[0].type = "__WRONG_CHANNEL_TYPE__";
        subscribeInput(receiver, name, name);
        const mismatch = planWireless(graph).resolution;
        expect(mismatch.links, `${nodeType}.${name}: mismatch`).toHaveLength(0);
        expect(mismatch.typeMismatch).toHaveLength(1);
        checked++;
      }
    }
  }
  console.log(`Registry matrix: ${Object.keys(schemas).length} schemas, ${checked} inputs, ${types.size} nominal types`);
  writeFileSync(resolve(dirname(snapshot!), "channel-schema-summary.json"), JSON.stringify({ schemas: Object.keys(schemas).length, checked, types: [...types].sort() }, null, 2));
});

function widgetScene(type = "STRING", widgetType = "text", channelName = "prompt") {
  const source = createNode({ id: 1, outputs: [slot(channelName, type)] });
  const channel = createNode({ id: 2, comfyClass: "FiLChannel", inputs: [slot("value.value0", "*")] });
  channel.inputs[0].label = channelName;
  const receiver = createNode({ id: 3, widgets: [{ name: channelName, type: widgetType, value: "local" }] });
  const graph = createGraph([source, channel, receiver]);
  source.connect!(0, channel, 0);
  return { source, channel, receiver, graph };
}

describe("same-named widgets without sockets", () => {
  it.each([["STRING", "text"], ["BOOLEAN", "toggle"], ["FLOAT", "number"], ["INT", "number"], ["COMBO", "combo"]])("%s reaches a native %s widget", (type, widgetType) => {
    const s = widgetScene(type, widgetType);
    expect(widgetFeeds(s.graph, planWireless(s.graph))).toHaveLength(1);
  });
  it("honors an unticked target", () => {
    const s = widgetScene("INT", "number", "seed");
    blockInput(s.receiver, "seed", "seed");
    expect(widgetFeeds(s.graph, planWireless(s.graph))).toEqual([]);
  });
  it("refuses two channels differing only by case instead of choosing the last", () => {
    const s = widgetScene("INT", "number", "seed");
    const other = createNode({ id: 4, comfyClass: "FiLChannel", inputs: [slot("value.value0", "*")] });
    other.inputs[0].label = "SEED";
    s.graph._nodes.push(other);
    s.source.connect!(0, other, 0);
    expect(widgetFeeds(s.graph, planWireless(s.graph))).toEqual([]);
  });
});
