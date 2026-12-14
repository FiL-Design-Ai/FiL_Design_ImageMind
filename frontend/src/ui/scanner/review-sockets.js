const textInputs = ["prompt", "negative_prompt", "custom_style"];
const nativeInputs = new Set(["config", "image", "width", "height", "clip"]);
const scannerSelector = '.lg-node[data-node-type="FiLOpticScanner"]';
// Classic paints wires behind the node. Let the ring overlap the left edge
// while keeping its center inside the node's pointer hit area.
const classicPortInset = 2;

let bridgePromise;

function measureTargets(node, host, getCenter) {
  const fields = [...host.querySelectorAll(".fil-section-block .fil-w-textarea")];
  if (fields.length !== textInputs.length) return [];
  return textInputs.flatMap((name, index) => {
    const slot = node.inputs?.findIndex(input => input.name === name);
    const field = fields[index];
    // Keep Custom Style reachable at its section header when v-show hides the field.
    const target = field.getClientRects().length
      ? field
      : field.closest(".fil-section-block")?.querySelector("button[aria-expanded]");
    if (slot == null || slot < 0 || !target?.getClientRects().length) return [];
    const rect = target.getBoundingClientRect();
    return [{ name, slot, center: getCenter(rect.top + rect.height / 2) }];
  });
}

function loadSocketBridge() {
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
      store: Object.values(layout).find(value => typeof value?.derivedSlotAnchorOf === "function"),
      onFrame: Object.values(canvas).find(value => typeof value === "function" && value.name === "onCanvasFrame"),
    }))
    .catch(() => null);
}

export function attachReviewSockets(node, host, canvas) {
  let view;
  let panel;
  let placements = [];
  let needsLayout = true;
  let disposed = false;
  let stopFrame;
  const classicCenters = new Map();
  const invalidate = () => {
    needsLayout = true;
    canvas?.setDirty(true, true);
  };
  const resize = new ResizeObserver(invalidate);
  const mutations = new MutationObserver(invalidate);
  const arrange = node.arrange;
  const arrangeReviewPorts = function (...args) {
    const liteGraph = globalThis.LiteGraph;
    if (!liteGraph || liteGraph.vueNodesMode || node.flags?.collapsed) return arrange.apply(this, args);

    // Keep the native row pitch and place their dots at the frame edges too.
    // Set these before arranging so the renderer measures the same hit boxes.
    const pitch = liteGraph.NODE_SLOT_HEIGHT;
    const firstY = (node.constructor.slot_start_y ?? 0) + 0.7 * pitch;
    let moved = false;
    function dock(slots, x) {
      slots.forEach((slot, row) => {
        const y = firstY + row * pitch;
        if (slot.pos?.[0] === x && slot.pos[1] === y) return;
        slot.pos = [x, y];
        moved = true;
      });
    }
    dock(node.inputs.filter(slot => nativeInputs.has(slot?.name)), classicPortInset);
    dock(node.outputs.filter(Boolean), node.size[0] - classicPortInset);

    const result = arrange.apply(this, args);
    if (!node.graph || !canvas?.ds || !host.offsetHeight) {
      if (moved) canvas?.setDirty(true, true);
      return result;
    }
    const { scale, offset } = canvas.ds;
    if (!scale) return result;
    const top = canvas.canvas.getBoundingClientRect().top;
    // Nodes 2.0 uses the datatype token for both connected and open ports.
    const palette = getComputedStyle(host);
    const colors = new Map();
    for (const slot of node.slots) {
      if (!slot) continue;
      const { type } = slot;
      if (!colors.has(type)) {
        colors.set(type, palette.getPropertyValue(`--color-datatype-${type}`).trim() || "#aaa");
      }
      const color = colors.get(type);
      slot.color_on = color;
      slot.color_off = color;
    }
    for (const { name, slot: index, center } of measureTargets(node, host, y => (y - top) / scale - offset[1] - node.pos[1])) {
      if (center < 0) continue;
      const slot = node.inputs[index];
      slot.alwaysVisible = true;
      slot._filLabelledByPanel = true;
      if (Math.abs((classicCenters.get(name) ?? -1) - center) >= 0.1) {
        classicCenters.set(name, center);
        moved = true;
      }
      if (slot.pos?.[0] === classicPortInset && Math.abs(slot.pos[1] - center) < 0.1) continue;
      slot.pos = [classicPortInset, center];
      // Recompute the same slot's hit box as well as the wire endpoint.
      node._measureSlot(slot, index, true);
    }
    // Classic can paint wires before the node is arranged. Refresh that layer
    // when the measured field center moves, even if the node size stayed fixed.
    if (moved) canvas.setDirty(true, true);
    return result;
  };
  if (arrange && node._measureSlot) node.arrange = arrangeReviewPorts;

  function measure() {
    const bounds = view.getBoundingClientRect();
    const scale = bounds.width / view.offsetWidth;
    if (!scale || !Number.isFinite(scale)) return [];

    return measureTargets(node, host, y => (y - bounds.top) / scale).flatMap(({ name, slot, center }) => {
      const row = view.querySelector(`[data-widget-name="${name}"]`);
      return row ? [{ row, slot, center }] : [];
    });
  }

  function watchView(nextView) {
    resize.disconnect();
    mutations.disconnect();
    view = nextView;
    panel = undefined;
    placements = [];
    needsLayout = true;
    resize.observe(host);
    if (view) resize.observe(view);
    mutations.observe(view ?? host, {
      subtree: true, childList: true, attributes: true,
      attributeFilter: ["class", "style", "data-linked", "aria-expanded"],
    });
  }
  watchView(null);

  loadSocketBridge().then(bridge => {
    if (disposed || !canvas || !bridge?.store || !bridge.onFrame || !globalThis.LiteGraph) return;
    const { store, onFrame } = bridge;
    const titleHeight = globalThis.LiteGraph.NODE_TITLE_HEIGHT;

    stopFrame = onFrame(canvas, "update", () => {
      const nextView = host.closest(scannerSelector);
      if (nextView !== view) watchView(nextView);
      if (!view || node.flags?.collapsed || !node.graph) return;
      if (needsLayout) {
        const nextPanel = host.querySelector(".fil-scanner-root");
        if (panel !== nextPanel) {
          if (panel) resize.unobserve(panel);
          panel = nextPanel;
          if (panel) resize.observe(panel);
        }
        needsLayout = false;
        placements = measure();
      }

      let moved = false;
      for (const { row, slot, center } of placements) {
        const anchor = store.derivedSlotAnchorOf(node.graph.rootGraph.id, node.id, slot, "input");
        if (!anchor) continue;

        // The frame and node share the same top edge in the Vue renderer.
        // Keep the host's horizontal anchor and its real slot index.
        const top = `${center.toFixed(2)}px`;
        if (row.style.getPropertyValue("--fil-review-port-center") !== top) {
          row.style.setProperty("--fil-review-port-center", top);
          row.setAttribute("data-fil-review-port", "");
        }
        const y = center - titleHeight;
        if (Math.abs(anchor.y - y) > 0.1) {
          anchor.y = y;
          moved = true;
        }
      }
      if (moved) canvas.setDirty(true, true);
    });
  });

  return () => {
    disposed = true;
    if (node.arrange === arrangeReviewPorts) node.arrange = arrange;
    stopFrame?.();
    resize.disconnect();
    mutations.disconnect();
  };
}
