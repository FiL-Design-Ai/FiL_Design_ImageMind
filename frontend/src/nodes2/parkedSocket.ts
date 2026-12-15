import type { LGraphSlot } from "@/types/comfy";

interface DrawableInput extends LGraphSlot {
  draw?: (...args: unknown[]) => void;
  isConnected?: boolean;
}

// Classic calls draw() for every compatible target while dragging, even
// with alwaysVisible=false. Suppress only the unused widget mirrors. Leave
// linked endpoints, slot types, graph serialization and Vue rows intact.
const parkedDrawState = new WeakMap<DrawableInput, { parked: boolean }>();

export function setWidgetSocketParked(slot: DrawableInput, parked: boolean): void {
  const state = parkedDrawState.get(slot);
  if (state) {
    state.parked = parked;
    return;
  }
  const { draw } = slot;
  if (!parked || !draw) return;
  const visibility = { parked };
  Object.defineProperty(slot, "draw", {
    configurable: true,
    writable: true,
    value(this: DrawableInput, ...args: unknown[]) {
      if (!visibility.parked || (this.isConnected ?? this.link != null)) {
        return draw.apply(this, args);
      }
    },
  });
  parkedDrawState.set(slot, visibility);
}
