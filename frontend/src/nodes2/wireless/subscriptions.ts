/**
 * Reading and writing what a receiver node remembers about channels.
 *
 * Two records, both keyed by input *name* (`wireless.md` §4): `subs` is "this
 * input takes that channel", `blocked` is "auto-distribution, not here". They
 * live in `node.properties`, which LiteGraph serialises and restores on its own
 * (`LGraphNode.ts:1038` / `:903`), so nothing here has to think about saving.
 *
 * Deliberately free of any cache or host knowledge — `resolve.ts` reads it, and
 * a cycle would form the moment this file imported the plan. The invalidation
 * that has to follow a write lives one layer up, in `targets.ts`.
 */

import type { WirelessChannel, WirelessNode, WirelessSubscriptions } from "./types";

export const WIRELESS_PROPERTY = "fil_wireless";

function bag(node: WirelessNode): WirelessSubscriptions | undefined {
  return node.properties?.[WIRELESS_PROPERTY] as WirelessSubscriptions | undefined;
}

/** Writable bag, created on demand — callers that only read must not use this. */
function ensureBag(node: WirelessNode): WirelessSubscriptions {
  const properties = (node.properties ??= {});
  const existing = properties[WIRELESS_PROPERTY] as WirelessSubscriptions | undefined;
  if (existing) return existing;
  const created: WirelessSubscriptions = {};
  properties[WIRELESS_PROPERTY] = created;
  return created;
}

/**
 * Drop the property once it holds nothing.
 *
 * An empty `fil_wireless: {}` on every node the user ever ticked and unticked
 * would end up in their saved workflow forever. Cheaper to clean up here than
 * to explain later.
 */
function pruneBag(node: WirelessNode): void {
  const current = bag(node);
  if (!current) return;
  const hasSubs = !!current.subs && Object.keys(current.subs).length > 0;
  const hasBlocked = !!current.blocked && Object.keys(current.blocked).length > 0;
  if (hasSubs || hasBlocked) return;
  delete node.properties![WIRELESS_PROPERTY];
}

export function subscriptionsOf(node: WirelessNode): Readonly<WirelessSubscriptions> {
  return bag(node) ?? {};
}

/** The channel this input is explicitly subscribed to, if any. */
export function subscribedChannel(node: WirelessNode, inputName: string): string | undefined {
  return bag(node)?.subs?.[inputName];
}

export function resolveSubscription(
  node: WirelessNode,
  inputName: string,
  channels: WirelessChannel[],
): WirelessChannel | undefined {
  const name = subscribedChannel(node, inputName);
  if (!name) return undefined;
  const source = bag(node)?.sources?.[inputName];
  if (source !== undefined) return channels.find((channel) => channel.sourceKey === source);
  const matches = channels.filter((channel) => (channel.legacyName ?? channel.name) === name);
  return matches.length === 1 ? matches[0] : undefined;
}

/** Freeze legacy subscriptions while their saved graph is intact. */
export function migrateSubscriptions(node: WirelessNode, channels: WirelessChannel[]): void {
  const target = bag(node);
  if (!target?.subs) return;
  for (const inputName of Object.keys(target.subs)) {
    if (target.sources && Object.hasOwn(target.sources, inputName)) continue;
    const channel = resolveSubscription(node, inputName, channels);
    (target.sources ??= {})[inputName] = channel?.sourceKey ?? null;
  }
}

/** Has the user told auto-distribution to leave this input alone for this channel? */
export function isBlocked(node: WirelessNode, inputName: string, channelName: string): boolean {
  return !!bag(node)?.blocked?.[inputName]?.includes(channelName);
}

/**
 * Bind an input to a channel by name, clearing any block that contradicts it.
 *
 * The two records must never both apply to the same pair: a subscription is the
 * user saying "yes, here", and a leftover block would then be an instruction
 * nobody could see and nothing would obey.
 */
export function subscribeInput(node: WirelessNode, inputName: string, channel: WirelessChannel | string): void {
  const channelName = typeof channel === "string" ? channel : channel.name;
  const target = ensureBag(node);
  (target.subs ??= {})[inputName] = channelName;
  const source = typeof channel === "string" ? undefined : channel.sourceKey;
  if (source !== undefined) (target.sources ??= {})[inputName] = source;
  else clearSource(target, inputName);
  unblockInput(node, inputName, channelName);
}

function clearSource(target: WirelessSubscriptions, inputName: string): void {
  if (!target.sources) return;
  delete target.sources[inputName];
  if (Object.keys(target.sources).length === 0) delete target.sources;
}

export function unsubscribeInput(node: WirelessNode, inputName: string): void {
  const target = bag(node);
  if (!target?.subs) return;
  delete target.subs[inputName];
  clearSource(target, inputName);
  if (Object.keys(target.subs).length === 0) delete target.subs;
  pruneBag(node);
}

export function blockInput(node: WirelessNode, inputName: string, channelName: string): void {
  const target = ensureBag(node);
  const blocked = (target.blocked ??= {});
  const forInput = (blocked[inputName] ??= []);
  if (!forInput.includes(channelName)) forInput.push(channelName);
}

export function unblockInput(node: WirelessNode, inputName: string, channelName: string): void {
  const target = bag(node);
  const forInput = target?.blocked?.[inputName];
  if (!forInput) return;
  const next = forInput.filter((name) => name !== channelName);
  if (next.length > 0) {
    target!.blocked![inputName] = next;
  } else {
    delete target!.blocked![inputName];
    if (Object.keys(target!.blocked!).length === 0) delete target!.blocked;
  }
  pruneBag(node);
}

/**
 * Forget the selected channel across one node.
 */
export function forgetChannel(node: WirelessNode, channel: WirelessChannel, channels: WirelessChannel[]): void {
  const target = bag(node);
  if (!target) return;

  if (target.subs) {
    for (const inputName of Object.keys(target.subs)) {
      if (resolveSubscription(node, inputName, channels) === channel) unsubscribeInput(node, inputName);
    }
  }

  if (target.blocked) {
    for (const inputName of Object.keys(target.blocked)) {
      unblockInput(node, inputName, channel.name);
    }
  }

  pruneBag(node);
}
