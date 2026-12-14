import { inputConnected } from "@/nodes2/graphAccess";
const viewSelector = '.lg-node[data-node-type="FiLDatasetForge"]';
const dockedNames = ["captions", "dataset_name", "seed", "caption_instruction", "dont_caption", "trigger_word", "class_token", "repeats"];
const classicInset = 2;

let bridgePromise;

function loadSocketBridge() {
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

function measureFields(node, host, getCenter, { names, findField }) {
  return names.flatMap(name => {
    const index = node.inputs?.findIndex(slot => slot.name === name);
    if (index == null || index < 0) return [];
    const slot = node.inputs[index];
    const field = findField(host, name, slot, node);
    if (!field?.getClientRects().length) return [];
    const rect = field.getBoundingClientRect();
    return [{ name, index, slot, center: getCenter(rect.top + rect.height / 2) }];
  });
}

export function attachPrototypeDockedInputs(node, host, canvas, profile) {
  const { selector, rowAttribute, centerProperty, findRow } = profile;
  const marked = `[${rowAttribute}]`;
  let view;
  let placements = [];
  let needsLayout = true;
  let stopped = false;
  let stopFrame;
  const classicCenters = new Map();
  const originalSlots = new Map();
  const invalidate = () => {
    needsLayout = true;
    if (!globalThis.LiteGraph?.vueNodesMode) canvas?.setDirty(true, true);
  };
  const resize = new ResizeObserver(invalidate);
  const mutations = new MutationObserver(invalidate);

  const arrange = node.arrange;
  const arrangeDockedInputs = function (...args) {
    const result = arrange.apply(this, args);
    const ds = canvas?.ds;
    if (globalThis.LiteGraph?.vueNodesMode || node.collapsed || !node.graph || !ds?.scale || !host.offsetHeight) return result;

    const top = canvas.canvas.getBoundingClientRect().top;
    let moved = false;
    for (const { name, index, slot, center } of measureFields(node, host, y => (y - top) / ds.scale - ds.offset[1] - node.pos[1], profile)) {
      if (center < 0) continue;
      if (!originalSlots.has(slot)) originalSlots.set(slot, [slot.pos, slot.alwaysVisible, slot._filLabelledByPanel]);
      slot.alwaysVisible = true;
      slot._filLabelledByPanel = true;
      if (Math.abs((classicCenters.get(name) ?? -1) - center) >= .1) {
        classicCenters.set(name, center);
        moved = true;
      }
      if (slot.pos?.[0] === classicInset && Math.abs(slot.pos[1] - center) < .1) continue;
      slot.pos = [classicInset, center];
      node._measureSlot(slot, index, true);
    }
    if (moved) canvas.setDirty(true, true);
    return result;
  };
  if (arrange && node._measureSlot) node.arrange = arrangeDockedInputs;

  function watchView(nextView) {
    resize.disconnect();
    mutations.disconnect();
    for (const row of view?.querySelectorAll(marked) ?? []) {
      row.removeAttribute(rowAttribute);
      row.style.removeProperty(centerProperty);
    }
    view = nextView;
    placements = [];
    needsLayout = true;
    resize.observe(host);
    if (view) resize.observe(view);
    mutations.observe(view ?? host, {
      subtree: true, childList: true, attributes: true,
      attributeFilter: ["data-socket-rows", "aria-expanded", "data-collapsed", "data-part", "data-linked"],
    });
  }
  watchView(null);

  function measureView() {
    const bounds = view.getBoundingClientRect();
    const scale = bounds.width / view.offsetWidth;
    if (!scale || !Number.isFinite(scale)) return [];
    return measureFields(node, host, y => (y - bounds.top) / scale, profile).flatMap(({ name, index, center }) => {
      const row = view.querySelector(`:is([data-part="widget-row"], [data-part="socket-row"])[data-widget-name="${name}"]`)
        ?? findRow?.(view, node, index);
      return row ? [{ row, index, center }] : [];
    });
  }

  void loadSocketBridge().then(bridge => {
    if (stopped || !canvas || !bridge?.store || !bridge.onFrame || !globalThis.LiteGraph) return;
    const { store, onFrame } = bridge;
    const titleHeight = globalThis.LiteGraph.NODE_TITLE_HEIGHT;
    stopFrame = onFrame(canvas, "update", () => {
      const nextView = host.closest(selector);
      if (nextView !== view) watchView(nextView);
      if (!view || node.collapsed || !node.graph) return;
      if (needsLayout) {
        needsLayout = false;
        placements = measureView();
        for (const row of view.querySelectorAll(marked)) {
          if (!placements.some(placement => placement.row === row)) {
            row.removeAttribute(rowAttribute);
            row.style.removeProperty(centerProperty);
          }
        }
      }

      let moved = false;
      for (const { row, index, center } of placements) {
        const anchor = store.derivedSlotAnchorOf(node.graph.rootGraph.id, node.id, index, "input");
        if (!anchor) continue;
        if (!row.hasAttribute(rowAttribute)) {
          row.setAttribute(rowAttribute, "");
          // Pulling this row out of flow moves the panel on the next frame.
          needsLayout = true;
        }
        const cssTop = `${center.toFixed(2)}px`;
        if (row.style.getPropertyValue(centerProperty) !== cssTop) row.style.setProperty(centerProperty, cssTop);
        const y = center - titleHeight;
        if (Math.abs(anchor.y - y) < .1) continue;
        anchor.y = y;
        moved = true;
      }
      if (moved) canvas.setDirty(true, true);
    });
  });

  return () => {
    stopped = true;
    if (node.arrange === arrangeDockedInputs) node.arrange = arrange;
    stopFrame?.();
    for (const [slot, [pos, visible, labelled]] of originalSlots) {
      slot.pos = pos;
      slot.alwaysVisible = visible;
      slot._filLabelledByPanel = labelled;
    }
    for (const row of view?.querySelectorAll(marked) ?? []) {
      row.removeAttribute(rowAttribute);
      row.style.removeProperty(centerProperty);
    }
    resize.disconnect();
    mutations.disconnect();
  };
}

export function attachDatasetDockedInputs(node, host, canvas) {
  return attachPrototypeDockedInputs(node, host, canvas, {
    names: dockedNames,
    selector: viewSelector,
    rowAttribute: "data-fil-dataset-docked",
    centerProperty: "--fil-dataset-port-center",
    findField(host, name, slot, node) {
      // Keep an existing captions link reachable when Manual is closed.
      if (name === "captions") {
        return host.querySelector(".fil-ds-caption-source ~ .fil-w-textarea-row .fil-w-textarea")
          ?? (inputConnected(node, slot) ? host.querySelector(".fil-ds-caption-source .fil-w-pill") : null);
      }
      if (name === "dataset_name") return host.querySelector(".fil-ds-settings .fil-w-text-input");
      const field = host.querySelector(`[data-fil-dataset-field="${name}"]`);
      return field?.querySelector(".fil-w-textarea, .fil-w-num-wrap, .fil-w-text-input") ?? field;
    },
  });
}
