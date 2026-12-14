import { describe, it, expect, vi } from "vitest";
import { hideWidget, type ComfyLikeWidget } from "@/nodes2/util";
import { NODE_MODULES } from "@/nodes2/nodeRegistry";
import { createNode } from "./fakes/comfyHost";
import contracts from "@/api/contracts.json";

// Mock domWidgetHost to avoid mounting real DOM components
vi.mock("@/nodes2/domWidgetHost", () => ({
  addFilDomWidget: () => ({ name: "fil_view", value: {} }),
  unmountAllFilWidgets: () => {},
}));

type ContractWidget = { name: string; default?: unknown; type?: string };

function widgetNamesFor(nodeId: string): string[] {
  const entry = (contracts as { data: Record<string, { inputs?: { required?: ContractWidget[]; optional?: ContractWidget[] } }> })
    .data[nodeId];
  if (!entry?.inputs) return [];
  return [...(entry.inputs.required ?? []), ...(entry.inputs.optional ?? [])].map((w) => w.name);
}

function buildRegisteredNode(nodeId: string) {
  const names = widgetNamesFor(nodeId);
  const node = createNode({
    comfyClass: nodeId,
    widgets: names.map((name) => ({ name, type: name === "sampler_name" || name === "scheduler" ? "combo" : "number", value: null })),
  });
  const nodeType = { prototype: {} } as { prototype: Record<string, unknown> };
  NODE_MODULES[nodeId].register(nodeType as never, {
    name: nodeId,
    input: { required: {} },
    output: [],
    output_name: [],
  } as never);

  const created = nodeType.prototype.onNodeCreated as ((this: unknown) => void) | undefined;
  created?.call(node);
  return node;
}

// Pixaroma XY Plot's core classification filter (reproduced verbatim from ComfyUI-Pixaroma/js/xy_plot/core.mjs)
function pixaromaClassifyWidget(w: ComfyLikeWidget) {
  if (!w || !w.name) return null;
  const name = String(w.name);
  if (name.startsWith("$$")) return null;
  const t = w.type;
  if (typeof t === "string" && t.startsWith("pixaroma_")) return null;
  if (!w.pixSweepable) {
    if (w.hidden || t === "hidden") return null;
    if (w.options && (w.options as { canvasOnly?: boolean }).canvasOnly === true) return null;
  }
  if (t === "number" || t === "slider") {
    return { name, type: "number" };
  }
  if (t === "combo") {
    return { name, type: "combo" };
  }
  if (t === "text" || t === "customtext" || t === "string") {
    return { name, type: "text" };
  }
  return null;
}

describe("Pixaroma XY Plot compatibility (pixSweepable)", () => {
  it("marks genuine hidden widgets with pixSweepable = true in hideWidget", () => {
    const widget: ComfyLikeWidget = { name: "steps", value: 20 };
    hideWidget(widget);

    expect(widget.hidden).toBe(true);
    expect(widget.options?.hidden).toBe(true);
    expect(widget.pixSweepable).toBe(true);
  });

  it("does NOT mark control_after_generate with pixSweepable", () => {
    for (const name of ["control_after_generate", "control after generate", "CONTROL_AFTER_GENERATE"]) {
      const controlWidget: ComfyLikeWidget = { name, value: "fixed" };
      hideWidget(controlWidget);

      expect(controlWidget.hidden).toBe(true);
      expect(controlWidget.options?.hidden).toBe(true);
      expect(controlWidget.pixSweepable).toBeFalsy();
    }
  });

  it("FiLKSampler marks its hidden native widgets with pixSweepable so Pixaroma discovers them", () => {
    const node = buildRegisteredNode("FiLKSampler");
    const widgets = (node.widgets ?? []) as ComfyLikeWidget[];

    const expectedSweepables = ["seed", "steps", "cfg", "sampler_name", "scheduler", "denoise", "eta"];
    for (const name of expectedSweepables) {
      const w = widgets.find((x) => x.name === name);
      expect(w, `Widget ${name} should exist on FiLKSampler`).toBeDefined();
      expect(w?.hidden, `Widget ${name} should be hidden`).toBe(true);
      expect(w?.pixSweepable, `Widget ${name} must have pixSweepable = true`).toBe(true);
    }

    // Run Pixaroma's filter
    const classified = widgets.map(pixaromaClassifyWidget).filter(Boolean);
    const classifiedNames = classified.map((c) => c?.name);

    for (const name of expectedSweepables) {
      expect(classifiedNames).toContain(name);
    }
  });

  it("FiLUltimateUpscale, FiLHighResFix, FiLTwoStageSamplerV2, FiLNoiseControl, FiLColorWizard, FiLTileAssembly expose sweepable widgets", () => {
    for (const nodeId of [
      "FiLUltimateUpscale",
      "FiLHighResFix",
      "FiLTwoStageSamplerV2",
      "FiLNoiseControl",
      "FiLColorWizard",
      "FiLTileAssembly",
      "FiLSeed",
    ]) {
      const node = buildRegisteredNode(nodeId);
      const widgets = (node.widgets ?? []) as ComfyLikeWidget[];
      const classified = widgets.map(pixaromaClassifyWidget).filter(Boolean);
      expect(classified.length, `${nodeId} should have sweepable widgets in Pixaroma`).toBeGreaterThan(0);
    }
  });
});
