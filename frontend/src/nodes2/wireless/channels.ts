/**
 * Scans a graph for live channels.
 *
 * A `FiLChannel` node carries one channel per *wired* input. Its inputs grow as
 * they are used (`io.Autogrow` in `nodes/node_channel.py`), so a single node can
 * broadcast a model, a VAE and a CLIP at once — and an input with nothing
 * plugged into it contributes no channel at all, because there is nothing to
 * broadcast yet (`wireless.md` §3).
 *
 * The name comes from the slot's label, which is what LiteGraph's own
 * "Rename Slot" writes (`LGraphCanvas.ts:8840`). No label means the channel is
 * named after its data type. Deliberately not a widget: with many inputs on one
 * node, one widget could only ever name one of them.
 *
 * One refinement to "no label": before falling all the way back to the bare
 * type, the channel borrows the *origin* slot's label when that slot was
 * renamed — a router whose outputs say `positive`/`negative` already knows
 * what each wire carries, and the channel might as well say so too. This is
 * only a better default for an unnamed slot; a name typed on the transmitter
 * always wins. A rename changes the display name but retains the source.
 */

import { inputLinkId } from "@/nodes2/graphAccess";
import {
  isChannelValueInput,
  type WirelessChannel,
  type WirelessGraph,
  type WirelessNode,
  type WirelessSlot,
} from "./types";
import { allNodes, isChannelNode, resolveLinkOrigin, type ResolvedOrigin } from "./graphAccess";
import { nameChannels, type RawChannel } from "./channelNaming";
import { isAutoLabel, restoreUserSlotNames } from "./slotLabels";

/**
 * The name the user gave this slot, if any.
 *
 * `label` is only a name when it is neither LiteGraph's own default for the
 * slot (`value0`, `value1`, ...) nor a label this pack wrote there itself —
 * `slotLabels.ts` keeps the receipt that tells those apart. Comparing against
 * the slot's *name* (`value.value0`) instead, as an early version did, saw a
 * mismatch on every channel and named all of them after the raw slot id.
 * Confirmed live: a freshly created, unrenamed node already carries
 * `label: "value0"`.
 */
function slotName(node: WirelessNode, slot: WirelessSlot): string | undefined {
  const label = slot.label?.trim();
  if (!label || isAutoLabel(node, slot)) return undefined;
  return label;
}

/**
 * A name borrowed from where the wire comes from, when that slot was renamed.
 *
 * Only a rename counts: the host also echoes a slot's own name into its label
 * for slots nobody touched (`fakes/comfyHost.ts` carries the receipt), and an
 * echo is a default, not a choice. So the label must both exist and differ
 * from the slot's name. When nothing qualifies the result is undefined and the
 * channel falls back to its type, as before.
 */
function originName(origin: ResolvedOrigin): string | undefined {
  const label = origin.label;
  if (label && !(origin.slotName && label === origin.slotName)) return label;
  // The slot's own name, when it says more than the bare type: a FiLSeed's
  // output calls itself SEED, and a channel forwarding it may as well — the
  // name then pairs with `seed` inputs by rule 8 without a rename. A slot
  // named after its type (MODEL, CONDITIONING) adds nothing and stays typed.
  const slotName = origin.slotName?.trim();
  if (slotName && slotName.toUpperCase() !== origin.type.toUpperCase()) return slotName;
  return undefined;
}

export function collectChannels(graph: WirelessGraph): WirelessChannel[] {
  const raw: RawChannel[] = [];

  for (const node of allNodes(graph)) {
    if (!isChannelNode(node)) continue;
    // A reload drops the labels of all but the first wired slot (see
    // `slotLabels.ts`); put the user's picked names back before reading them,
    // so every plan — the panel's and the queue-time one alike — sees them.
    restoreUserSlotNames(node);
    collectFromNode(graph, node, raw);
  }

  return nameChannels(raw);
}

function collectFromNode(graph: WirelessGraph, node: WirelessNode, raw: RawChannel[]): void {
  (node.inputs ?? []).forEach((input, slotIndex) => {
    // By name, not by position: this frontend lists widget-backed inputs in the
    // same array, and an autogrown node's slots are `value0`, `value1`, ... in
    // whatever order the schema hands them over.
    if (!input || !isChannelValueInput(input.name)) return;
    const linkId = inputLinkId(node, slotIndex);
    if (linkId == null) return;

    const origin = resolveLinkOrigin(graph, linkId);
    if (!origin) return; // dangling link id — treat as if nothing were plugged in

    raw.push({
      nodeId: node.id,
      slotIndex,
      type: origin.type,
      origin_id: origin.origin_id,
      origin_slot: origin.origin_slot,
      // The physical link survives autogrow compaction, unlike its slot index.
      sourceKey: JSON.stringify([String(node.id), String(linkId), String(origin.origin_id), origin.origin_slot]),
      customName: slotName(node, input) ?? originName(origin),
    });
  });
}
