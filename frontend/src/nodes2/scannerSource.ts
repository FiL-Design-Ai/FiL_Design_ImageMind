import { graphLink, inputConnected, inputLinkId } from "@/nodes2/graphAccess";
import type { LGraphNode } from "@/types/comfy";
import { findFilWidget } from "@/nodes2/util";
import { livePlan } from "@/nodes2/wireless/livePlan";
import type { WirelessGraph } from "@/nodes2/wireless/types";
import { wirelessEnabled } from "@/stores/settings/wirelessSettings";

export const SCANNER_VIEW_WIDGET = "fil_scanner_view";

export function scannerSource(node: LGraphNode | undefined, name: "clip" | "config") {
  const index = node?.inputs?.findIndex((slot) => slot.name === name) ?? -1;
  const graph = node?.graph;
  const link = inputLinkId(node, index);
  const native = node as (LGraphNode & { getInputNode?(index: number): LGraphNode | null }) | undefined;
  if (link != null) {
    const originId = graphLink(graph, link)?.origin_id;
    const origin = graph ? native?.getInputNode?.(index) : undefined;
    return {
      connected: true,
      node: origin ?? (originId == null ? undefined : graph?.getNodeById?.(originId)),
    };
  }
  const feed = index >= 0 && graph && wirelessEnabled() && livePlan(graph as WirelessGraph).resolution.links
    .find((item) => String(item.target_id) === String(node?.id) && item.target_slot === index);
  return feed
    ? { connected: true, node: graph?.getNodeById?.(feed.origin_id) }
    : { connected: false, node: undefined };
}

export function analysisWidget(node: LGraphNode | null | undefined, name: string): string {
  if (!node || inputConnected(node, name)) return "";
  const value = findFilWidget(node, name)?.value;
  if (typeof value !== "string") return "";
  const plain = value.trim().replace(/^(?:✅|💰|👁️)\s+/, "");
  return /^\(.*\)$/.test(plain) ? "" : plain;
}

export function clipDisplayName(checkpoint: string): string {
  const filename = checkpoint.split(/[\\/]/).at(-1) ?? checkpoint;
  const short = filename.replace(/\.(?:safetensors|gguf|bin|pt)$/i, "");
  // This checkpoint has a stable, shorter name in the design. Other
  // checkpoints retain the loader's filename, including their variant.
  return short.toLowerCase() === "qwen3.5_9b_w4a8_gptq" ? "Qwen3.5 9B" : short;
}
