// The canvas serializes its paint. Keep the workflow's original palette
// when displaying the modern skin, including custom colours on import.
import { ACTIVE_PALETTE } from "@/styles/brand";

export function framePaint() {
  return { color: ACTIVE_PALETTE.panelAlt, bgcolor: ACTIVE_PALETTE.panel, boxcolor: ACTIVE_PALETTE.accent };
}
const sides = ["inputs", "outputs"];
const portKeys = ["pos", "color_on", "color_off"];

function snapshotPorts(node) {
  const ports = {};
  for (const side of sides) {
    ports[side] = new Map((node[side] ?? []).filter(Boolean).map(slot => [
      slot.name, { pos: slot.pos && Array.from(slot.pos), color_on: slot.color_on, color_off: slot.color_off },
    ]));
  }
  return ports;
}

export function preserveFrameColors(proto) {
  const saved = new WeakMap();
  const { onNodeCreated, onConfigure, onSerialize } = proto;
  proto.onNodeCreated = function (...args) {
    const result = onNodeCreated?.apply(this, args);
    saved.set(this, { color: this.color, bgcolor: this.bgcolor, boxcolor: this.boxcolor, ports: snapshotPorts(this) });
    return result;
  };
  proto.onConfigure = function (data, ...args) {
    const original = saved.get(this);
    if (original) {
      if (data?.inputs || data?.outputs) original.ports = snapshotPorts(data);
      for (const key of Object.keys(framePaint())) {
        if (typeof data?.[key] === "string") original[key] = data[key];
      }
    }
    return onConfigure?.call(this, data, ...args);
  };
  proto.onSerialize = function (data, ...args) {
    const result = onSerialize?.call(this, data, ...args);
    const original = saved.get(this);
    if (original) {
      for (const [key, colour] of Object.entries(framePaint())) {
        if (data[key] === colour) data[key] = original[key];
      }
      // Slots may be shared with the live graph. Never move a wire while
      // serializing or copy link IDs from the previously loaded workflow.
      for (const side of sides) {
        if (!Array.isArray(data[side])) continue;
        data[side] = data[side].map(slot => {
          if (!slot) return slot;
          const before = original.ports[side].get(slot.name);
          const copy = { ...slot };
          for (const key of portKeys) {
            if (before?.[key] === undefined) delete copy[key];
            else copy[key] = before[key];
          }
          return copy;
        });
      }
    }
    return result;
  };
}
