import { graphLink, inputConnected, inputLinkId, outputLinkIds } from "@/nodes2/graphAccess";
import { findFilWidget } from "@/nodes2/util";
import type { LGraphNode } from "@/types/comfy";
import profiles from "../../../../data/modelResolutionProfiles.json";
import { modelResolutionSize } from "./modelResolutionSize";

export type Size = { width: number; height: number };
type SourceSize = Size & { grid?: number };
type Source = { node: LGraphNode; slot: number };
const latentGrids: Record<string, number> = {
  EmptyLatentImage: 8,
  EmptySD3LatentImage: 8,
  EmptyFlux2LatentImage: 16,
  EmptyQwenImageLayeredLatentImage: 8,
};

function nodeType(node: LGraphNode) {
  return node.comfyClass ?? node.type ?? "";
}

function sourceOf(node: LGraphNode, input: string | number): Source | undefined {
  const link = graphLink(node.graph, inputLinkId(node, input));
  const source = link?.origin_id == null ? null : node.graph?.getNodeById?.(link.origin_id);
  if (source && link?.origin_slot != null) return { node: source, slot: link.origin_slot };
}

function localNumber(node: LGraphNode, name: string) {
  const value = inputConnected(node, name) ? undefined : findFilWidget(node, name)?.value;
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : undefined;
}

function modelResolution(node: LGraphNode) {
  if (["profile", "aspect_ratio", "megapixels"].some(name => inputConnected(node, name))) return;
  const profile = findFilWidget(node, "profile")?.value;
  const ratio = findFilWidget(node, "aspect_ratio")?.value;
  const mp = localNumber(node, "megapixels");
  if (typeof profile !== "string" || typeof ratio !== "string" || mp === undefined) return;
  const p = profiles[profile as keyof typeof profiles];
  const size = modelResolutionSize(profile, ratio, mp);
  if (!p || !size?.valid) return;
  const grid = p.latent === "flux2" || p.latent === "h3_image" ? 16 : 8;
  return { width: size.width, height: size.height, grid };
}

function widgetSize(node: LGraphNode, grid?: number): SourceSize | undefined {
  function dimension(name: string) {
    if (!inputConnected(node, name)) return localNumber(node, name);
    const source = sourceOf(node, name);
    if (!source || nodeType(source.node) !== "FiLModelResolution") return;
    if (source.node.mode === 2 || source.node.mode === 4) return;
    const size = modelResolution(source.node);
    if (source.slot === 0) return size?.width;
    if (source.slot === 1) return size?.height;
  }
  const width = dimension("width");
  const height = dimension("height");
  if (!width || !height) return;
  return grid
    ? { width: Math.floor(width / grid) * grid, height: Math.floor(height / grid) * grid, grid }
    : { width, height };
}

function loadedImageSize(node: LGraphNode): Size | undefined {
  if (inputConnected(node, "image")) return;
  const name = findFilWidget(node, "image")?.value;
  if (typeof name !== "string") return;
  const image = (node.imgs as HTMLImageElement[] | undefined)?.[0];
  if (!image?.naturalWidth || !image.naturalHeight) return;
  const query = new URLSearchParams(image.src.split("?")[1]);
  const filename = [query.get("subfolder"), query.get("filename")].filter(Boolean).join("/");
  if (filename === name && query.get("type") === "input")
    return { width: image.naturalWidth, height: image.naturalHeight };
}

function sourceSize(source: Source | undefined, visited = new Set<LGraphNode>()): SourceSize | undefined {
  if (!source) return;
  const { node, slot } = source;
  if (visited.has(node) || node.mode === 2 || node.mode === 4) return;
  visited.add(node);
  const type = nodeType(node);
  if (type === "Reroute") return sourceSize(sourceOf(node, 0), visited);
  if (type === "FiLModelResolution" && slot === 2) return modelResolution(node);
  if (slot !== 0) return;
  const grid = latentGrids[type];
  if (grid) return widgetSize(node, grid);
  if (type === "EmptyImage" || type === "ImageScale") return widgetSize(node);
  if (type === "LoadImage") return loadedImageSize(node);
  if (type === "VAEEncode" || type === "VAEEncodeTiled") {
    const image = sourceSize(sourceOf(node, "pixels"), visited);
    if (image) return { width: image.width, height: image.height };
  }
  if (type === "RepeatLatentBatch" || type === "LatentUpscaleBy") {
    const latent = sourceSize(sourceOf(node, "samples"), visited);
    if (type === "RepeatLatentBatch") return latent;
    const scale = localNumber(node, "scale_by");
    const scaled = latent?.grid && scale ? scaleSize(latent, scale, 1, "latent") : undefined;
    if (scaled) return { ...scaled, grid: latent?.grid };
  }
}

export function hiResFixSampler(script: LGraphNode | undefined): LGraphNode | undefined {
  if (!script?.graph || script.mode === 2 || script.mode === 4) return;
  const graph = script.graph;
  const seen = new Set<LGraphNode>();
  const samplers = new Set<LGraphNode>();
  function follow(node: LGraphNode, output: string | number) {
    if (seen.has(node) || node.mode === 2 || node.mode === 4) return;
    seen.add(node);
    for (const id of outputLinkIds(node, output)) {
      const link = graphLink(graph, id);
      if (link?.target_id == null || link.target_slot == null) continue;
      const target = graph.getNodeById?.(link.target_id);
      if (!target || target.mode === 2 || target.mode === 4) continue;
      const type = nodeType(target);
      const input = target.inputs?.[link.target_slot]?.name;
      if (type === "FiLKSampler" && input === "script") samplers.add(target);
      if (type === "FiLNoiseControl" && input === "script") follow(target, 0);
      if (type === "Reroute") follow(target, 0);
    }
  }
  follow(script, "script");
  if (samplers.size === 1) return samplers.values().next().value;
}

function pythonRound(value: number) {
  const lower = Math.floor(value);
  return value - lower === 0.5 ? lower + (lower % 2) : Math.round(value);
}

function scaleSize(input: SourceSize, scale: number, passes: number, mode: "latent" | "pixel"): Size | undefined {
  const grid = input.grid;
  if (!grid) return;
  const resize = (extent: number) => {
    for (let pass = 0; pass < passes; pass++) {
      extent = mode === "latent"
        ? Math.max(1, pythonRound(extent / grid * scale)) * grid
        : Math.floor(pythonRound(extent * scale) / grid) * grid;
    }
    return extent;
  };
  const width = resize(input.width);
  const height = resize(input.height);
  if (width > 0 && height > 0) return { width, height };
}

export function hiResFixEstimate(sampler: LGraphNode | undefined, options: {
  mode: string;
  scale?: number;
  iterations: number;
  pixelModel: boolean;
}) {
  if (!sampler) return;
  const input = sourceSize(sourceOf(sampler, "latent") ?? sourceOf(sampler, "latent_image"));
  if (!input || input.width <= 0 || input.height <= 0) return;
  const { mode, scale, iterations, pixelModel } = options;
  if (!input.grid) return { input };
  const vae = inputConnected(sampler, "vae") || inputConnected(sampler, "optional_vae");
  if (iterations <= 0 || ((mode === "pixel" || mode === "both") && (!vae || !pixelModel)))
    return { input, output: input };
  if (scale === undefined || inputConnected(sampler, "sigmas")) return { input };
  if (mode === "latent") return { input, output: scaleSize(input, scale, iterations, "latent") };
  if (mode === "pixel" || mode === "both")
    return { input, output: scaleSize(input, scale, mode === "both" ? iterations : 1, "pixel") };
  // Auto's branch depends on the runtime model (or guider).
  const latent = scaleSize(input, scale, iterations, "latent");
  const pixel = vae ? scaleSize(input, scale, 1, "pixel") : undefined;
  if (latent && pixel && latent.width === pixel.width && latent.height === pixel.height)
    return { input, output: latent };
  return { input, latent, pixel };
}
