let bridgePromise;

export function loadSocketBridge() {
  // Nodes 2.0 computes link anchors separately from the visible slot elements.
  // Use the chunks the current host already loaded. Older hosts keep the
  // compact rows, and LiteGraph still uses the Scanner's existing panel anchors.
  async function loadedChunk(prefix) {
    const url = performance.getEntriesByType("resource")
      .map(entry => new URL(entry.name))
      .find(url => url.origin === location.origin && url.pathname.startsWith(`/assets/${prefix}-`));
    return url ? import(/* @vite-ignore */ url.href) : {};
  }
  return bridgePromise ??= Promise.all([loadedChunk("graphTraversalUtil"), loadedChunk("litegraph")])
    .then(([layout, canvas]) => ({
      // ComfyUI frontend 1.62 moved the layout store into the LiteGraph chunk.
      store: [...Object.values(layout), ...Object.values(canvas)].find(value => typeof value?.derivedSlotAnchorOf === "function"),
      onFrame: Object.values(canvas).find(value => typeof value === "function" && value.name === "onCanvasFrame"),
    }))
    .catch(() => null);
}
