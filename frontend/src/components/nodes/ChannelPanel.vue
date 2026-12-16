<script setup lang="ts">
/**
 * FiLChannel panel — one row per channel this transmitter carries, and the gear
 * that says where each one goes.
 *
 * The node's inputs grow as they are used, and every wired input is its own
 * channel (`wireless.md` §3a), so this panel is a list, not a single control.
 * A row shows the channel's colour (the same one the canvas overlay draws
 * with), its name, and how many inputs it currently feeds.
 *
 * The gear opens the target list: every input in the graph of that type, ticked
 * where the channel lands. Ticks start on, because auto-distribution already
 * reaches everything it can — so unticking is the meaningful action, and it is
 * remembered on the receiving node (`wireless/subscriptions.ts`).
 *
 * The same list also opens itself, unprompted, the moment a wire lands in this
 * node and that wire turns out to create an ambiguity somewhere (rule 3 or
 * rule 7 — two channels of one type, or a node with two identical-type inputs
 * like a KSampler's `positive`/`negative`). Without this, the only sign
 * anything needed a decision was a row in the "Wireless" bottom-panel tab, and
 * nothing pointed a user there right when the decision became necessary — see
 * `wireless.md` for the incident that prompted adding it. What opens depends
 * on the ambiguity's shape: a whole same-type cluster on one node gets the
 * cluster modal (every input as a row, every channel as a chip, one confirm
 * for all of it, pre-selected from what the user confirmed before —
 * `wirelessMemory.ts`); a single input with rival channels keeps the target
 * list. Rule 8 (`resolve.ts`) settles name-pairable clusters before either
 * modal is needed, so both only appear when names did not already answer.
 *
 * A third question opens the moment a CONDITIONING wire lands, before either
 * of those: "positive or negative?" The sampler's two inputs are both bare
 * CONDITIONING and nothing downstream can tell them apart, so the one who
 * plugs the wire in is asked once, and the answer is written onto the slot
 * (`setUserSlotName`). Because that rides on the node, it serialises with the
 * workflow — reopen the file, or restart ComfyUI and open it, and the slot is
 * already named, so the question is asked once per wire, never once per
 * session. Naming the channel is also what lets rule 8 settle the cluster,
 * which is why this question runs ahead of the ambiguity ones. Every unnamed
 * CONDITIONING wire is asked — the user's word, not exclusion's deduction,
 * decides positive versus negative.
 *
 * `channel.ts` cannot call straight into this component for it: it is an async
 * component, so a wire drawn the instant the node exists can fire
 * `onConnectionsChange` before `onMounted` here has run — confirmed live, not
 * theoretical. `channel.ts` instead leaves a note on the plain node object
 * (`_filPendingAmbiguityChecks` for the where-to questions,
 * `_filPendingNamingChecks` for the positive/negative one), and `refresh()`
 * below drains them every time it runs — on mount, so a check made before this
 * component existed still lands, and on every poll after, as the fallback if
 * `onMounted` itself is what was too slow.
 */
import { inputConnected } from "@/nodes2/graphAccess";
import { computed, onMounted, onUnmounted, ref, shallowRef } from "vue";
import type { FilNodeState } from "@/nodes2/filState";
import { usePanelText } from "@/composables/usePanelText";
import { useI18n } from "@/composables/useI18n";
import FilButton from "@/components/widgets/FilButton.vue";
import FilIcon from "@/components/widgets/FilIcon.vue";
import FilModal from "@/components/widgets/FilModal.vue";
import FilToggle from "@/components/widgets/FilToggle.vue";
import { noteChannelPairs, pairedInputFor, noteNamingAnswer, namingAnswerHint } from "@/stores/wirelessMemory";
import { useToastStore } from "@/stores/toastStore";
import {
  applySlotColors,
  applySlotNames,
  assignCluster,
  channelColorFor,
  channelTargets,
  invalidateWirelessPlan,
  isAutoLabel,
  isBlocked,
  isChannelValueInput,
  livePlan,
  nodeTitleById,
  setChannelTarget,
  setUserSlotName,
  subscribedChannel,
  takeOverWiredInput,
  undoTakeOver,
  type AmbiguousEntry,
  type ChannelTarget,
  type TakeOverUndo,
  type WirelessChannel,
  type WirelessGraph,
  type WirelessNode,
  type WirelessPlan,
} from "@/nodes2/wireless";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

type HostGraph = WirelessGraph & { setDirtyCanvas?: (a: boolean, b: boolean) => void };

function hostNode(): (WirelessNode & { graph?: HostGraph }) | undefined {
  return props.state.node as (WirelessNode & { graph?: HostGraph }) | undefined;
}

const plan = shallowRef<WirelessPlan | null>(null);

/**
 * Re-read the plan, cheaply.
 *
 * `livePlan` hands back the *same object* until something in the graph that
 * could change the answer has changed, so this is a fingerprint walk and a
 * reference compare — the overlay already pays that on every frame.
 *
 * Polled rather than event-driven on purpose: the things this panel shows move
 * for reasons LiteGraph does not announce to an extension — a slot renamed
 * through core's own "Rename Slot", a wire drawn into some other node across
 * the canvas. The alternatives were patching host methods to find out, which
 * this pack has been burned by before (`CLAUDE.md`), or showing stale counts.
 */
function refresh(): void {
  const graph = hostNode()?.graph;
  if (!graph || !Array.isArray(graph._nodes)) return;
  const next = livePlan(graph);
  if (next !== plan.value) {
    plan.value = next;
    if (next.disabled) {
      modalOpen.value = false;
      clusterOpen.value = false;
    } else if (modalOpen.value) syncTargets();
  }
  closeResolvedCluster();
  syncSlots(graph);
  if (next.disabled) return;
  drainPendingNamingChecks();
  drainPendingAmbiguityChecks();
}

/**
 * Make each wired socket look like what it carries: the channel's name on
 * the label, and the real type's colour on the dot instead of the flat
 * wildcard tone — see `slotLabels.ts` and `slotColors.ts` for why each needs
 * its own care (a receipt for the name, a reset-on-disconnect for the
 * colour). Folded into one pass since both walk the same slots at the same
 * moments: this poll, and the immediate call from `onConnectionsChange`.
 */
function syncSlots(graph: WirelessGraph): void {
  const node = hostNode();
  if (!node) return;
  const naming = new Map<string, string>();
  for (const channel of channels.value) {
    const slot = node.inputs?.[channel.slotIndex];
    if (slot) naming.set(slot.name, channel.name);
  }
  const free: number[] = [];
  node.inputs?.forEach((slot, index) => {
    if (isChannelValueInput(slot.name) && !naming.has(slot.name)) free.push(index);
  });
  if (free.length !== freeSlots.value.length || free.some((n, i) => n !== freeSlots.value[i])) {
    freeSlots.value = free;
  }
  const namesChanged = applySlotNames(node, naming);
  const colorsChanged = applySlotColors(graph, node);
  if (namesChanged || colorsChanged) redraw();
}

const POLL_MS = 500;
let timer: number | undefined;

onMounted(() => {
  refresh();
  // A wire landing on this node has to show up at once, not on the next tick —
  // `channel.ts` calls this from `onConnectionsChange`.
  props.state.ui.refresh = refresh;
  timer = window.setInterval(refresh, POLL_MS);
});
onUnmounted(() => {
  if (timer !== undefined) window.clearInterval(timer);
  if (props.state.ui.refresh === refresh) delete props.state.ui.refresh;
});

/**
 * Consume every slot `channel.ts` flagged since the last drain, and open the
 * target list for the first one that turns out ambiguous (rule 3 or rule 7).
 *
 * Called from inside `refresh()`, after `plan.value` is already current for
 * this tick — checking `resolution.ambiguous` here does not need its own
 * fresh resolve. Slots that were never ambiguous (the common case: the wire
 * just resolved cleanly, or rule 8 paired it by name) are consumed just the
 * same, so they are not re-checked on the next poll.
 *
 * Which modal opens depends on the shape of what is ambiguous. Two or more
 * same-type inputs colliding on one node (rule 7 — `positive`/`negative`) is
 * one decision about several inputs, so it gets the cluster modal, one screen
 * for all of them. Anything else — one input, several rival channels (rule
 * 3) — is a decision about one channel and keeps the channel's target list.
 */
function drainPendingAmbiguityChecks(): void {
  const node = hostNode() as (WirelessNode & { _filPendingAmbiguityChecks?: number[] }) | undefined;
  const pending = node?._filPendingAmbiguityChecks;
  if (!node || !pending?.length) return;
  // One question at a time: while the naming question is up, leave this queue
  // where it is — the refresh after it closes drains it. A name often settles
  // the ambiguity too (rule 8), so asking "where to" first would ask twice.
  if (namingOpen.value) return;
  node._filPendingAmbiguityChecks = [];

  const ambiguous = plan.value?.resolution.ambiguous ?? [];

  // One decision per node: a cluster is whatever same-type inputs on one node
  // are ambiguous together, whatever channel happens to be asking.
  const groups = new Map<string, AmbiguousEntry[]>();
  for (const entry of ambiguous) {
    const key = `${String(entry.node_id)}:${entry.type}`;
    const group = groups.get(key);
    if (group) group.push(entry);
    else groups.set(key, [entry]);
  }

  for (const slotIndex of pending) {
    const channel = channels.value.find((c) => c.slotIndex === slotIndex);
    if (!channel) continue;
    if (!ambiguous.some((a) => a.candidates.includes(channel.name))) continue;

    let cluster: AmbiguousEntry | undefined;
    for (const group of groups.values()) {
      if (group.length < 2) continue;
      const involves = group.find((a) => a.candidates.includes(channel.name));
      if (involves) {
        cluster = involves;
        break;
      }
    }

    if (cluster) openCluster(cluster.node_id, cluster.type);
    else openTargets(channel);
    break; // one modal at a time — any further pending slots stay resolvable via the gear
  }
}

/** The channels this node carries — one per wired input, in slot order. */
const channels = computed<WirelessChannel[]>(() => {
  const id = String(hostNode()?.id);
  return (plan.value?.channels ?? []).filter((c) => String(c.nodeId) === id);
});

function receivers(channelName: string): number {
  return (plan.value?.resolution.links ?? []).filter((l) => l.channelName === channelName).length;
}

/**
 * Where the channel's data actually comes from — the transmitter only
 * forwards. The canvas wire shows it while it is on screen; this answers for
 * a panel row that does not: hover the name, see the source node and the
 * type it carries.
 */
function channelTooltip(channel: WirelessChannel): string {
  const graph = hostNode()?.graph;
  if (!graph) return channel.name;
  const from = nodeTitleById(graph, channel.origin_id);
  return `${t("channel_origin_from", "From")} ${from} · ${t("channel_origin_type", "type")} ${channel.type}`;
}

function redraw(): void {
  hostNode()?.graph?.setDirtyCanvas?.(true, true);
}

const toasts = useToastStore();

/*
 * Inline rename — the pencil on a channel row. Naming is what powers rule 8's
 * pairing and the positive/negative question, yet the only way to name a
 * channel before this was LiteGraph's hidden "Rename Slot". Writing goes
 * through `setUserSlotName`, exactly like the naming question, so a rename is
 * the user's word (no receipt) and survives a reload via `fil_channel_names`.
 */
const renamingSlot = ref<number | null>(null);
const renameDraft = ref("");

const renameHint = computed(() => t("channel_rename_hint", "Rename this channel"));

function startRename(channel: WirelessChannel): void {
  renamingSlot.value = channel.slotIndex;
  renameDraft.value = channel.name;
}

function commitRename(): void {
  const node = hostNode();
  const slotIndex = renamingSlot.value;
  renamingSlot.value = null;
  if (!node || slotIndex == null) return;
  const slot = node.inputs?.[slotIndex];
  if (!slot) return;
  if (setUserSlotName(node, slot, renameDraft.value)) {
    invalidateWirelessPlan();
    refresh();
    redraw();
  }
}

function cancelRename(): void {
  renamingSlot.value = null;
}

const modalOpen = ref(false);
const editing = shallowRef<WirelessChannel | null>(null);
const targets = shallowRef<ChannelTarget[]>([]);

const targetSearchQuery = ref("");
const targetFilterMode = ref<"all" | "active" | "available">("all");

const filteredTargets = computed(() => {
  let list = targets.value;
  const q = targetSearchQuery.value.trim().toLowerCase();
  if (q) {
    list = list.filter(
      (t) =>
        t.title.toLowerCase().includes(q) ||
        t.inputLabel.toLowerCase().includes(q) ||
        t.inputName.toLowerCase().includes(q),
    );
  }
  if (targetFilterMode.value === "active") {
    list = list.filter((t) => t.checked || t.state === "on");
  } else if (targetFilterMode.value === "available") {
    list = list.filter((t) => !t.disabled && !t.checked);
  }
  return list;
});

function channelIdentity(channel: WirelessChannel): string {
  return channel.sourceKey ?? channel.name;
}

function syncTargets(): void {
  const graph = hostNode()?.graph;
  if (!graph || !plan.value || !editing.value) {
    targets.value = [];
    return;
  }
  const identity = channelIdentity(editing.value);
  const current = plan.value.channels.find((channel) => channelIdentity(channel) === identity);
  if (!current) {
    targets.value = [];
    modalOpen.value = false;
    editing.value = null;
    return;
  }
  editing.value = current;
  targets.value = channelTargets(graph, plan.value, editing.value);
}

function openTargets(channel: WirelessChannel): void {
  refresh();
  targetSearchQuery.value = "";
  targetFilterMode.value = "all";
  if (plan.value?.disabled) return;
  editing.value = channel;
  modalOpen.value = true;
  syncTargets();
}

function toggleTarget(target: ChannelTarget): void {
  const graph = hostNode()?.graph;
  const node = graph?.getNodeById?.(target.nodeId);
  if (!graph || !node || !plan.value || !editing.value) return;

  setChannelTarget(plan.value, node, target.inputName, editing.value, !target.checked);
  refresh();
  syncTargets();
  redraw();
}

/**
 * The "already wired" row's switch: the user's explicit choice to drop the
 * real wire and take this channel instead (`targets.ts` does the actual
 * swap). Rule 1 keeps automatics off a wired input — it does not bind the
 * user's own hand.
 */
function takeOver(target: ChannelTarget): void {
  const graph = hostNode()?.graph;
  const node = graph?.getNodeById?.(target.nodeId);
  if (!graph || !node || !editing.value) return;

  const undo = takeOverWiredInput(graph, node, target.inputName, editing.value);
  refresh();
  syncTargets();
  redraw();

  // A takeover drops a wire the user drew, so give them a way back while the
  // toast lives. Undo re-connects the origin and removes the subscription.
  if (undo) offerTakeOverUndo(graph, node, undo);
}

function offerTakeOverUndo(graph: HostGraph, node: WirelessNode, undo: TakeOverUndo): void {
  toasts.success(t("channel_takeover_done", "Channel replaced the wire"), {
    action: {
      label: t("channel_takeover_undo", "Undo"),
      onClick: () => {
        undoTakeOver(graph, node, undo);
        refresh();
        syncTargets();
        redraw();
      },
    },
  });
}

const takeoverHint = computed(() =>
  t("channel_target_takeover", "Replace the real wire with this channel"),
);

/** Explain assignments and unresolved rows without changing their eligibility. */
function reason(target: ChannelTarget): string {
  switch (target.state) {
    case "on":
      return target.assignment === "explicit"
        ? t("channel_target_explicit", "Assigned manually")
        : t("channel_target_automatic", "Assigned automatically");
    case "wired":
      return t("channel_target_wired", "A real wire has priority");
    case "typeMismatch":
      return `${t("channel_target_type_mismatch", "Incompatible types")}: ${editing.value?.type} → ${target.inputType}`;
    case "otherChannel":
      return `${t("channel_target_other", "on channel")} ${target.otherChannelName ?? ""}`.trim();
    case "selfLoop":
      return t("channel_target_self", "would create a dependency cycle");
    default:
      switch (target.unassignedReason) {
        case "blocked":
          return t("channel_target_blocked", "Disabled for this input");
        case "nameMismatch":
          return t("channel_target_name_mismatch", "Different field name — select explicitly");
        case "ambiguous":
          return `${t("channel_target_ambiguous", "Choose an assignment")}: ${target.candidateChannels?.join(", ")}`;
        default:
          return t("channel_target_available", "Available for assignment");
      }
  }
}

/*
 * The cluster modal — one screen for one node's same-type inputs (rule 7's
 * `positive`/`negative` being the case that motivated it). The per-channel
 * target list asks "where does this channel go"; this one asks the paired
 * question "which channel goes to each of these inputs", and answers all of
 * it with one confirm.
 */

interface ClusterRow {
  inputName: string;
  inputLabel: string;
  /** The source currently picked for this input, if any. */
  chosen: string | null;
}

const clusterOpen = ref(false);
const clusterReceiver = shallowRef<WirelessNode | null>(null);
const clusterType = ref("");
const clusterRows = ref<ClusterRow[]>([]);

const clusterCandidates = computed<WirelessChannel[]>(() =>
  (plan.value?.channels ?? []).filter((c) => c.type === clusterType.value),
);

const clusterNodeName = computed(() => {
  const node = clusterReceiver.value;
  return node?.title?.trim() || node?.comfyClass || node?.type || "";
});

const clusterHasChoices = computed(() => clusterRows.value.some((row) => row.chosen));

/**
 * The modal exists to answer a question; when the graph stops asking it, the
 * modal goes away. Wiring the inputs one at a time is the live case: after
 * the first wire the pair cannot complete, so the modal rightly opens — and
 * after the second, rule 8 (or a hand-drawn wire, or a subscription) settles
 * the cluster, leaving the question stale. Without this, an answered question
 * stayed on screen until the user noticed and closed it by hand.
 */
function closeResolvedCluster(): void {
  if (!clusterOpen.value || !clusterReceiver.value) return;
  const nodeId = String(clusterReceiver.value.id);
  const type = clusterType.value;
  const stillAsked = (plan.value?.resolution.ambiguous ?? []).some(
    (entry) => String(entry.node_id) === nodeId && entry.type === type,
  );
  if (!stillAsked) clusterOpen.value = false;
}

function openCluster(nodeId: string | number, type: string): void {
  const graph = hostNode()?.graph;
  const receiver = graph?.getNodeById?.(nodeId);
  if (!receiver) return;

  clusterReceiver.value = receiver;
  clusterType.value = type;

  // The decision's rows: this node's inputs of the cluster type that are
  // still open. A real wire (rule 1) and a subscription (rule 2) have both
  // already settled what they settle; neither is this modal's to revisit.
  const rows: ClusterRow[] = [];
  for (const input of receiver.inputs ?? []) {
    if (!input || input.type !== type) continue;
    if (inputConnected(receiver, input)) continue;
    if (subscribedChannel(receiver, input.name)) continue;
    rows.push({ inputName: input.name, inputLabel: input.label?.trim() || input.name, chosen: null });
  }

  // Pre-select what the user already confirmed once: a remembered pair whose
  // input is one of these rows and whose channel is still on offer. A
  // preference only — every row stays editable until the confirm below.
  const taken = new Set<string>();
  for (const channel of clusterCandidates.value) {
    const remembered = pairedInputFor(channel.name);
    if (!remembered) continue;
    const row = rows.find((r) => r.inputName === remembered && !r.chosen);
    if (!row || taken.has(channel.name)) continue;
    if (isBlocked(receiver, row.inputName, channel.name)) continue;
    if (String(channel.origin_id) === String(receiver.id)) continue;
    row.chosen = channelIdentity(channel);
    taken.add(channel.name);
  }

  clusterRows.value = rows;
  clusterOpen.value = true;
}

function chooseClusterChannel(row: ClusterRow, channel: WirelessChannel): void {
  const source = channelIdentity(channel);
  // A channel lands on one input of the cluster: picking it here takes it
  // back wherever another row had it. Clicking the picked chip clears it.
  for (const other of clusterRows.value) {
    if (other !== row && other.chosen === source) other.chosen = null;
  }
  row.chosen = row.chosen === source ? null : source;
}

type ClusterOptionState = "chosen" | "taken" | "blocked" | "selfLoop" | "free";

function clusterOptionState(row: ClusterRow, channel: WirelessChannel): ClusterOptionState {
  const receiver = clusterReceiver.value;
  if (!receiver) return "free";
  const source = channelIdentity(channel);
  if (row.chosen === source) return "chosen";
  if (clusterRows.value.some((r) => r !== row && r.chosen === source)) return "taken";
  if (isBlocked(receiver, row.inputName, channel.name)) return "blocked";
  if (String(channel.origin_id) === String(receiver.id)) return "selfLoop";
  return "free";
}

/** The disabled chips explain themselves, the way the target list's rows do. */
function clusterOptionReason(row: ClusterRow, channel: WirelessChannel): string {
  switch (clusterOptionState(row, channel)) {
    case "taken":
      return t("channel_cluster_taken", "already picked for another input");
    case "blocked":
      return t("channel_cluster_blocked", "excluded from this input");
    case "selfLoop":
      return t("channel_target_self", "would create a dependency cycle");
    default:
      return "";
  }
}

function confirmCluster(): void {
  const receiver = clusterReceiver.value;
  if (!receiver) return;
  const assignments = clusterRows.value.flatMap((row) => {
    const channel = clusterCandidates.value.find((candidate) => channelIdentity(candidate) === row.chosen);
    return channel ? [{ inputName: row.inputName, channelName: channel.name, channel }] : [];
  });
  if (assignments.length === 0) return;

  assignCluster(receiver, assignments);
  // Remembered for the next cluster that asks the same question — never for
  // wiring anything on its own (`wirelessMemory.ts`).
  noteChannelPairs(assignments);

  clusterOpen.value = false;
  refresh();
  redraw();
}

/*
 * The naming question — asked the moment a CONDITIONING wire lands in one of
 * this node's own sockets: "positive or negative?" The sampler's two inputs
 * are both bare CONDITIONING, and nothing about the data itself says which is
 * which (rule 7), so the one who plugs the wire in is the only one who knows.
 * Asking *then* is what makes the answer cheap and certain — and writing it
 * onto the slot is what makes it asked only once.
 *
 * The answer goes through `setUserSlotName`, which is exactly core's "Rename
 * Slot": the label on the slot, and no receipt. That is load-bearing twice
 * over — the pack never overwrites it again, and it serialises with the
 * workflow, so reopening the file (or restarting ComfyUI and opening it) finds
 * the slot already named and never queues this question. `channel.ts`'s
 * `graphBeingConfigured` guard is the other half: a restored wire never
 * queues a check at all.
 */

const namingOpen = ref(false);
/** The transmitter slot the question is about; null while no question is up. */
const namingSlotIndex = ref<number | null>(null);
/** The answer to pre-highlight, remembered from the last time this was asked. */
const namingSuggested = ref<string | null>(null);

const namingHint = computed(() =>
  t(
    "channel_ask_hint",
    "Name it once — the answer is saved in the workflow and decides which sampler input the channel feeds.",
  ),
);

/** True while a slot's channel is called nothing but its type (numbered or not). */
function isTypeOnlyChannelName(channel: WirelessChannel): boolean {
  return channel.name === channel.type || channel.name.startsWith(`${channel.type} `);
}

function drainPendingNamingChecks(): void {
  const node = hostNode() as (WirelessNode & { _filPendingNamingChecks?: number[] }) | undefined;
  const pending = node?._filPendingNamingChecks;
  if (!node || !pending?.length) return;
  // While any question is up, leave the queue where it is — the refresh that
  // follows closing it drains this one. Consuming now would swallow the ask.
  if (namingOpen.value || clusterOpen.value || modalOpen.value) return;

  // One question at a time: slots are consumed one by one, whatever stays
  // unasked goes back on the queue for the refresh after this question is
  // answered. Every unnamed CONDITIONING wire earns its ask — only the user
  // knows whether what they plugged is positive or negative; silent exclusion
  // ("the second wire must be the other one") was decided against the user's
  // word and is gone.
  const remaining: number[] = [];
  for (let i = 0; i < pending.length; i++) {
    const slotIndex = pending[i];
    if (namingOpen.value) {
      remaining.push(slotIndex);
      continue;
    }
    const channel = channels.value.find((c) => c.slotIndex === slotIndex);
    if (!channel || channel.type !== "CONDITIONING") continue;

    const slot = node.inputs?.[slotIndex];
    if (!slot) continue;
    if (!isAutoLabel(node, slot)) continue; // already named — the once-only promise
    if (!isTypeOnlyChannelName(channel)) continue; // the origin already says what it is

    namingSlotIndex.value = slotIndex;
    namingSuggested.value = namingAnswerHint();
    namingOpen.value = true;
  }
  node._filPendingNamingChecks = remaining;
}

/**
 * Answer the question. `answer` is the name picked; null means "leave it
 * unnamed" (closing without choosing reads the same). Either way the question
 * is spent — it does not come back for this wire.
 */
function answerNaming(answer: string | null): void {
  const node = hostNode() as (WirelessNode & { _filPendingAmbiguityChecks?: number[] }) | undefined;
  const slotIndex = namingSlotIndex.value;
  namingOpen.value = false;
  namingSlotIndex.value = null;

  if (answer) noteNamingAnswer(answer);

  if (node && slotIndex != null && answer) {
    const slot = node.inputs?.[slotIndex];
    if (slot && setUserSlotName(node, slot, answer)) {
      // The name changed, so the plan — and anything rule 8 can now settle —
      // has to be recomputed before the next read.
      invalidateWirelessPlan();
    }
    // The ambiguity check this same wire queued is now stale: a name changes
    // what the wire can resolve, and a modal asking "where to" right after
    // "what is" would ask twice for one wire. Drop it. A skip keeps its
    // check — with no name, the where-to question still stands.
    if (node._filPendingAmbiguityChecks) {
      node._filPendingAmbiguityChecks = node._filPendingAmbiguityChecks.filter((s) => s !== slotIndex);
    }
  }
  refresh();
  redraw();
}

// ComfyUI can expose two free slots on a new node. Read the real slots
// instead of inventing a spare past the schema limit.
const freeSlots = shallowRef<number[]>([]);
const tr = usePanelText();
const emptyHint = computed(() =>
  t("channel_panel_empty", "Plug something in — every wired input becomes its own channel."),
);
const gearHint = computed(() => t("channel_panel_gear", "Choose where this channel goes"));
const noTargetsHint = computed(() =>
  t("channel_targets_none", "Nothing in the graph has a free input of this type."),
);
const clusterHint = computed(() =>
  t(
    "channel_cluster_hint",
    "Several inputs of one type on this node. Pick a channel for each — nothing is connected until you confirm.",
  ),
);
const clusterOkLabel = computed(() => t("channel_cluster_connect", "Connect"));
</script>

<template>
  <div class="fil-channel-panel">
    <div v-if="plan?.disabled || !channels.length" class="fil-channel-empty-box">
      <span class="fil-channel-empty-icon">📡</span>
      <span class="fil-channel-empty-text">{{ plan?.disabled ? t("channel_disabled", "Wireless channels are disabled") : emptyHint }}</span>
    </div>

    <div
      v-for="channel in channels"
      :key="`${channel.slotIndex}:${channel.name}`"
      class="fil-channel-row"
      :style="{ order: channel.slotIndex }"
    >
      <span class="fil-channel-dot" :style="{ background: channelColorFor(channel) }" />
      <input
        v-if="renamingSlot === channel.slotIndex"
        v-model="renameDraft"
        class="fil-channel-rename"
        type="text"
        @keyup.enter="commitRename"
        @keyup.escape="cancelRename"
        @blur="commitRename"
      />
      <span v-else class="fil-channel-name" :title="channelTooltip(channel)">{{ channel.name }}</span>
      <span v-if="!plan?.disabled" class="fil-channel-count" :title="tr('Receivers', 'Получатели')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 6v9q0 3 3 3h8M5 10h11"/><circle cx="5" cy="4" r="2"/><circle cx="18" cy="10" r="2"/><circle cx="18" cy="18" r="2"/></svg>
        {{ receivers(channel.name) }}
      </span>
      <button
        v-if="renamingSlot !== channel.slotIndex"
        type="button"
        class="fil-channel-pencil"
        :title="renameHint"
        :aria-label="renameHint"
        @click="startRename(channel)"
      >
        <FilIcon name="pencil" :size="14" />
      </button>
      <button
        type="button"
        class="fil-channel-gear"
        :disabled="plan?.disabled"
        :title="gearHint"
        :aria-label="gearHint"
        @click="openTargets(channel)"
      >
        <FilIcon name="gear" :size="14" />
      </button>
    </div>

    <div v-for="(slot, i) in freeSlots" :key="slot" class="fil-channel-add" :style="{ order: slot }" :title="emptyHint">
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v12M2 8h12"/></svg>
      {{ freeSlots.length > 1 ? tr("Channel", "Канал") + " " + (i + 1) : tr("Connect channel", "Подключить канал") }}
    </div>

    <FilModal
      v-model:open="modalOpen"
      :title="`${t('channel_targets_title', 'Channel goes to')} — ${editing?.name ?? ''}`"
      width="460px"
    >
      <p v-if="editing" class="fil-channel-origin">{{ channelTooltip(editing) }}</p>
      <div v-if="targets.length > 0" class="fil-channel-filter-bar">
        <div class="fil-channel-search-box">
          <FilIcon name="search" :size="13" class="fil-channel-search-icon" />
          <input
            v-model="targetSearchQuery"
            type="text"
            class="fil-channel-search-input"
            :placeholder="t('channel_search_placeholder', 'Search nodes or inputs...')"
          />
          <button
            v-if="targetSearchQuery"
            type="button"
            class="fil-channel-search-clear"
            @click="targetSearchQuery = ''"
          >
            ✕
          </button>
        </div>
        <div class="fil-channel-filter-chips">
          <button
            type="button"
            class="fil-channel-filter-chip"
            :class="{ active: targetFilterMode === 'all' }"
            @click="targetFilterMode = 'all'"
          >
            {{ t('channel_filter_all', 'All') }}
          </button>
          <button
            type="button"
            class="fil-channel-filter-chip"
            :class="{ active: targetFilterMode === 'active' }"
            @click="targetFilterMode = 'active'"
          >
            {{ t('channel_filter_active', 'Active') }}
          </button>
          <button
            type="button"
            class="fil-channel-filter-chip"
            :class="{ active: targetFilterMode === 'available' }"
            @click="targetFilterMode = 'available'"
          >
            {{ t('channel_filter_available', 'Available') }}
          </button>
        </div>
      </div>

      <p v-if="targets.length === 0" class="fil-channel-empty">{{ noTargetsHint }}</p>
      <p v-else-if="filteredTargets.length === 0" class="fil-channel-empty">
        {{ t('channel_search_no_match', 'No matching nodes found for this filter.') }}
      </p>
      <ul v-else class="fil-channel-targets">
        <li v-for="target in filteredTargets" :key="`${target.nodeId}:${target.inputName}`" class="fil-channel-target">
          <span class="fil-channel-target-text">
            <span class="fil-channel-target-heading">
              <span class="fil-channel-target-node">{{ target.title }}</span>
              <span class="fil-channel-target-input">{{ target.inputLabel }}</span>
            </span>
            <span class="fil-channel-target-reason">{{ reason(target) }}</span>
          </span>
          <FilToggle
            v-if="target.state === 'wired'"
            bare
            :title="takeoverHint"
            model-value="OFF"
            @update:model-value="takeOver(target)"
          />
          <FilToggle
            v-else-if="!target.disabled"
            bare
            :model-value="target.checked ? 'ON' : 'OFF'"
            @update:model-value="toggleTarget(target)"
          />
        </li>
      </ul>
    </FilModal>

    <FilModal
      v-model:open="clusterOpen"
      :title="`${t('channel_cluster_title', 'Where do the channels go?')} — ${clusterNodeName}`"
      width="460px"
    >
      <p class="fil-channel-empty">{{ clusterHint }}</p>
      <div class="fil-channel-cluster">
        <div v-for="row in clusterRows" :key="row.inputName" class="fil-channel-cluster-row">
          <span class="fil-channel-cluster-input" :title="row.inputName">{{ row.inputLabel }}</span>
          <div class="fil-channel-cluster-options">
            <button
              v-for="channel in clusterCandidates"
              :key="channel.name"
              type="button"
              class="fil-channel-chip"
              :class="{ 'is-chosen': clusterOptionState(row, channel) === 'chosen' }"
              :disabled="clusterOptionState(row, channel) !== 'free' && clusterOptionState(row, channel) !== 'chosen'"
              :title="clusterOptionReason(row, channel)"
              :style="{ borderColor: clusterOptionState(row, channel) === 'chosen' ? channelColorFor(channel) : undefined }"
              @click="chooseClusterChannel(row, channel)"
            >
              <span class="fil-channel-dot" :style="{ background: channelColorFor(channel) }" />
              <span class="fil-channel-chip-name">{{ channel.name }}</span>
            </button>
          </div>
        </div>
      </div>
      <div class="fil-channel-cluster-footer">
        <FilButton variant="accent" :label="clusterOkLabel" :disabled="!clusterHasChoices" @click="confirmCluster" />
      </div>
    </FilModal>

    <FilModal
      v-model:open="namingOpen"
      :title="t('channel_ask_title', 'Positive or negative?')"
      width="380px"
      @close="namingSlotIndex = null"
    >
      <p class="fil-channel-empty">{{ namingHint }}</p>
      <div class="fil-channel-naming-actions">
        <FilButton
          variant="accent"
          :class="{ 'is-suggested': namingSuggested === 'positive' }"
          :label="t('channel_ask_positive', 'Positive')"
          @click="answerNaming('positive')"
        />
        <FilButton
          variant="danger"
          :class="{ 'is-suggested': namingSuggested === 'negative' }"
          :label="t('channel_ask_negative', 'Negative')"
          @click="answerNaming('negative')"
        />
        <FilButton :label="t('channel_ask_skip', 'Leave unnamed')" @click="answerNaming(null)" />
      </div>
    </FilModal>
  </div>
</template>

<style scoped>
/* Off-screen Vue widgets get a fixed host height from ComfyUI. Measuring
   that height as content would add the socket row again on every frame. */
:global(.fil-node-shell:has(> .fil-channel-panel)) {
  height: auto;
}

.fil-channel-panel {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 6px 2px;
  width: 100%;
  box-sizing: border-box;
}

.fil-channel-empty-box {
  order: 1000;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  box-sizing: border-box;
  border-radius: var(--fil-field-radius);
  border: 1px dashed color-mix(in srgb, var(--fil-accent) 35%, transparent);
  background: color-mix(in srgb, var(--fil-accent) 6%, transparent);
  color: var(--fil-muted);
  font-size: 11px;
  line-height: 1.35;
}

.fil-channel-empty-icon {
  font-size: 14px;
}
.fil-channel-empty-text {
  flex: 1;
}

.fil-channel-empty,
.fil-channel-origin {
  margin: 0;
  padding: 4px 2px;
  font-size: 11px;
  line-height: 1.35;
  color: var(--fil-muted);
}

.fil-channel-row, .fil-channel-add {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: 0 0 32px;
  min-width: 0;
  padding: 0 4px 0 10px;
  box-sizing: border-box;
  border-radius: var(--fil-field-radius);
  background: var(--fil-ui-panelAlt, var(--fil-surface-2));
}
.fil-channel-row:is(:hover,:focus-within) { background: var(--fil-ui-hover, var(--fil-surface-3)); }
.fil-channel-row > .fil-channel-dot { margin-right: 4px; width: 7px; height: 7px; }
.fil-channel-row > .fil-channel-name { font-weight: 600; }
.fil-channel-add {
  flex-basis: 32px;
  gap: 6px;
  color: var(--fil-muted);
  background: transparent;
  font-size: 12px;
}
.fil-channel-add svg, .fil-channel-count svg {
  width: 13px; height: 13px; fill: none; stroke: currentColor; stroke-width: 1.7;
  stroke-linecap: round; stroke-linejoin: round;
}
.fil-channel-add svg { color: var(--fil-accent); }
.fil-channel-row > .fil-channel-count {
  display: flex; align-items: center; gap: 5px; min-width: 32px; font-size: 12px;
}
.fil-channel-row > button { width: 25px; height: 24px; padding: 0; }
.fil-channel-row > .fil-channel-gear {
  color: var(--fil-accent);
  background: var(--fil-ui-tint);
}
.fil-channel-row > .fil-channel-gear:is(:hover,:focus-visible):enabled {
  background: var(--fil-accent);
  color: var(--fil-accent-ink, #121212);
}

.fil-channel-dot {
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.fil-channel-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--fil-text);
}

/* How many inputs this channel currently feeds — the number that answers
   "did it actually go anywhere", which the original pack only ever answered
   in the browser console. */
.fil-channel-count {
  flex: 0 0 auto;
  min-width: 18px;
  text-align: center;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--fil-muted);
}

.fil-channel-gear,
.fil-channel-pencil {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  width: 22px;
  height: 22px;
  border: none;
  border-radius: var(--fil-field-radius);
  background: transparent;
  color: var(--fil-muted);
  cursor: pointer;
  transition: background 0.12s, color 0.12s;
}

.fil-channel-gear:hover,
.fil-channel-pencil:hover {
  background: var(--fil-surface-3);
  color: var(--fil-text);
}

.fil-channel-gear:focus-visible,
.fil-channel-pencil:focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: 1px;
}

.fil-channel-targets {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 320px;
  overflow-y: auto;
}

.fil-channel-target {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 5px 6px;
  border-radius: var(--fil-field-radius);
}

.fil-channel-target:hover {
  background: var(--fil-surface-2);
}

.fil-channel-target-text {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex: 1 1 auto;
  min-width: 0;
}

.fil-channel-target-heading {
  display: flex;
  align-items: baseline;
  gap: 6px;
  min-width: 0;
}

.fil-channel-target-node {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--fil-text);
}

.fil-channel-target-input {
  flex: 0 0 auto;
  font-size: 11px;
  color: var(--fil-muted);
}

.fil-channel-target-reason {
  font-size: 10px;
  color: var(--fil-muted);
  opacity: 0.8;
  overflow-wrap: anywhere;
}

.fil-channel-cluster {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}

.fil-channel-cluster-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 6px;
  border-radius: var(--fil-field-radius);
  background: var(--fil-surface-2);
}

.fil-channel-cluster-input {
  font-size: 12px;
  font-weight: 600;
  color: var(--fil-text);
}

.fil-channel-cluster-options {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.fil-channel-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  padding: 4px 8px;
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-field-radius);
  background: var(--fil-surface-1);
  color: var(--fil-text);
  font-size: 11px;
  cursor: pointer;
  transition: background 0.12s, border-color 0.12s, opacity 0.12s;
}

.fil-channel-chip:hover:not(:disabled) {
  background: var(--fil-surface-3);
}

.fil-channel-chip.is-chosen {
  background: var(--fil-surface-3);
}

.fil-channel-chip:disabled {
  cursor: default;
  opacity: 0.45;
}

.fil-channel-chip:focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: 1px;
}

.fil-channel-chip-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.fil-channel-cluster-footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

.fil-channel-naming-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
}

/* The remembered answer, pre-highlighted in the naming question. A ring, not a
   pressed state — the user still has to click it. */
.fil-channel-naming-actions .is-suggested {
  outline: 2px solid var(--fil-accent);
  outline-offset: 1px;
}

.fil-channel-rename {
  flex: 1 1 auto;
  min-width: 0;
  box-sizing: border-box;
  padding: 2px 6px;
  border: 1px solid var(--fil-accent);
  border-radius: var(--fil-field-radius);
  background: var(--fil-surface-1);
  color: var(--fil-text);
  font-size: 12px;
  outline: none;
}

.fil-channel-filter-bar {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}

.fil-channel-search-box {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
}

.fil-channel-search-icon {
  position: absolute;
  left: 8px;
  color: var(--fil-muted);
  pointer-events: none;
}

.fil-channel-search-input {
  width: 100%;
  height: 26px;
  padding: 0 24px 0 26px;
  border-radius: var(--fil-field-radius, 4px);
  border: 1px solid color-mix(in srgb, var(--fil-muted) 30%, transparent);
  background: color-mix(in srgb, var(--fil-surface-bg, #1a1a24) 80%, black);
  color: var(--fil-text, #fff);
  font-size: 11px;
  outline: none;
  box-sizing: border-box;
}

.fil-channel-search-input:focus {
  border-color: var(--fil-accent, #ff9900);
}

.fil-channel-search-clear {
  position: absolute;
  right: 6px;
  background: none;
  border: none;
  color: var(--fil-muted);
  font-size: 10px;
  cursor: pointer;
  padding: 2px 4px;
}

.fil-channel-filter-chips {
  display: flex;
  gap: 4px;
}

.fil-channel-filter-chip {
  padding: 2px 8px;
  font-size: 10px;
  border-radius: 10px;
  border: 1px solid color-mix(in srgb, var(--fil-muted) 25%, transparent);
  background: transparent;
  color: var(--fil-muted);
  cursor: pointer;
  transition: all 0.15s ease;
}

.fil-channel-filter-chip:hover {
  color: var(--fil-text, #fff);
  border-color: color-mix(in srgb, var(--fil-muted) 50%, transparent);
}

.fil-channel-filter-chip.active {
  background: color-mix(in srgb, var(--fil-accent, #ff9900) 18%, transparent);
  border-color: var(--fil-accent, #ff9900);
  color: var(--fil-text, #fff);
  font-weight: bold;
}
</style>
