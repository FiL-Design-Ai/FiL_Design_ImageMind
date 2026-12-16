import { loadSocketBridge } from "./socket-bridge.js";

// Keep native Vue input dots (including the free autogrow slot). LiteGraph
// stores the wire endpoints separately from the DOM used for drag/drop.
export function dockChannel(frame, node, canvas) {
  let store, unsubscribe, raf, stopped = false;
  const anchors = new Map();
  function align() {
    if (!node.graph || node.flags?.collapsed || node.graph !== canvas.graph) return;
    let moved = false;
    for (const [index, y] of anchors) {
      const anchor = store.derivedSlotAnchorOf((node.graph.rootGraph ?? node.graph).id, node.id, index, "input");
      if (!anchor || Math.abs(anchor.y - y) < .1) continue;
      anchor.y = y;
      moved = true;
    }
    if (moved) canvas.setDirty(true, true);
  }
  function measure() {
    raf = 0;
    if (stopped || !frame.offsetWidth) return;
    const box = frame.getBoundingClientRect();
    const scale = box.width / frame.offsetWidth;
    if (!scale) return;
    anchors.clear();
    for (const dot of frame.querySelectorAll('[data-part="node-slots"] [data-slot-key]')) {
      const match = /-in-(\d+)$/.exec(dot.dataset.slotKey);
      if (!match) continue;
      const rect = dot.getBoundingClientRect();
      if (rect.height) anchors.set(Number(match[1]), ((rect.top + rect.bottom) / 2 - box.top) / scale - LiteGraph.NODE_TITLE_HEIGHT);
    }
    align();
  }
  function schedule() { if (!raf) raf = requestAnimationFrame(measure); }
  const resize = new ResizeObserver(schedule);
  const changes = new MutationObserver(schedule);
  loadSocketBridge().then(bridge => {
    if (stopped || !bridge?.store || !bridge.onFrame) return;
    store = bridge.store;
    frame.setAttribute("data-fil-channel", "");
    resize.observe(frame);
    changes.observe(frame, { subtree: true, childList: true, attributeFilter: ["data-slot-key"] });
    unsubscribe = bridge.onFrame(canvas, "update", align);
    schedule();
  });
  return {
    sync() {},
    dispose() {
      stopped = true;
      cancelAnimationFrame(raf);
      unsubscribe?.();
      resize.disconnect();
      changes.disconnect();
      frame.removeAttribute("data-fil-channel");
    },
  };
}
