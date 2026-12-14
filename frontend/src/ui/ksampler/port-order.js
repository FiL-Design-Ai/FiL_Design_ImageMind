const inputNames = ["model", "positive", "negative", "latent", "noise", "guider", "sampler", "sigmas", "vae", "script"];
const outputNames = ["latent", "denoised_output", "image", "model", "positive", "negative", "vae"];
const nodeSelector = '.lg-node[data-node-type="FiLKSampler"]';
// Classic draws wires behind the frame. Let the dots overlap the edges,
// with their centers still inside the node for pointer hit testing.
const classicPortInset = 2;

let bridgePromise;

function rank(names, slot) {
  const index = names.indexOf(slot?.name);
  return index < 0 ? names.length : index;
}

function placeClassicPorts(slots, names, x, firstY, pitch) {
  let moved = false;
  const ordered = slots.slice().sort((a, b) => rank(names, a) - rank(names, b));
  ordered.forEach((slot, row) => {
    const y = firstY + row * pitch;
    if (slot.pos?.[0] === x && slot.pos[1] === y) return;
    slot.pos = [x, y];
    moved = true;
  });
  return moved;
}

function loadVueBridge() {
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

export function attachKSamplerPortOrder(node, canvas) {
  const arrange = node.arrange;
  if (typeof arrange !== "function") return;
  const savedPorts = new WeakMap();
  const serializableFields = ["pos", "color_on", "color_off"];
  node.arrange = function (...args) {
    const liteGraph = globalThis.LiteGraph;
    if (!liteGraph || liteGraph.vueNodesMode || this.flags?.collapsed) return arrange.apply(this, args);

    // Match the Nodes 2.0 datatype color for both linked and open ports.
    const palette = getComputedStyle(canvas?.canvas ?? document.documentElement);
    const colors = new Map();
    for (const slot of [...(this.inputs ?? []), ...(this.outputs ?? [])]) {
      if (!slot) continue;
      if (!savedPorts.has(slot)) {
        savedPorts.set(slot, Object.fromEntries(serializableFields.map(key => [key, slot[key]])));
      }
      const { type } = slot;
      if (!colors.has(type)) {
        colors.set(type, palette.getPropertyValue(`--color-datatype-${type}`).trim() || "#aaa");
      }
      const color = colors.get(type);
      slot.color_on = color;
      slot.color_off = color;
    }

    // Keep the arrays in schema order. LiteGraph stores link indices into them.
    const pitch = liteGraph.NODE_SLOT_HEIGHT;
    const firstY = (this.constructor.slot_start_y ?? 0) + 0.7 * pitch;
    const inputs = this.inputs.filter(slot => slot && !slot.widget);
    const inputsMoved = placeClassicPorts(inputs, inputNames, classicPortInset, firstY, pitch);
    const outputsMoved = placeClassicPorts(this.outputs.filter(Boolean), outputNames, this.size[0] - classicPortInset, firstY, pitch);
    const result = arrange.apply(this, args);
    if (inputsMoved || outputsMoved) canvas?.setDirty(true, true);
    return result;
  };
  const serialize = node.onSerialize;
  node.onSerialize = function (data, ...args) {
    const result = serialize?.call(this, data, ...args);
    for (const side of ["inputs", "outputs"]) {
      if (!Array.isArray(data[side])) continue;
      // Some LiteGraph versions share their live slot arrays with the
      // serializer. Restore visual-only properties on copies of the slots.
      data[side] = data[side].map((slot, index) => {
        const saved = savedPorts.get(this[side]?.[index]);
        if (!saved) return slot;
        const record = { ...slot };
        for (const key of serializableFields) {
          if (key === "pos" && this[side]?.[index]?.widget) continue;
          if (saved[key] === undefined) delete record[key];
          else record[key] = saved[key];
        }
        return record;
      });
    }
    return result;
  };

  let view;
  let anchors = [];
  let needsLayout = true;
  let stopFrame;
  let disposed = false;
  const invalidate = () => { needsLayout = true; };
  const mutations = new MutationObserver(invalidate);
  const resize = new ResizeObserver(invalidate);

  function watchView(nextView) {
    mutations.disconnect();
    resize.disconnect();
    anchors = [];
    needsLayout = true;
    view = nextView;
    if (!view) return;
    resize.observe(view);
    mutations.observe(view, {
      subtree: true, childList: true, attributes: true,
      attributeFilter: ["data-slot-key", "data-collapsed"],
    });
  }

  function measureVuePorts() {
    const bounds = view.getBoundingClientRect();
    const scale = bounds.width / view.offsetWidth;
    if (!scale || !Number.isFinite(scale)) return [];

    const ports = [];
    for (const row of view.querySelectorAll('[data-part="node-slots"] .lg-slot')) {
      const dot = row.querySelector("[data-slot-key]");
      const key = dot?.getAttribute("data-slot-key").match(/-(in|out)-(\d+)$/);
      if (!key) continue;
      const index = Number(key[2]);
      const input = key[1] === "in";
      const names = input ? inputNames : outputNames;
      const slot = (input ? node.inputs : node.outputs)[index];
      row.style.order = String(rank(names, slot));
      ports.push({ dot, index, side: input ? "input" : "output" });
    }

    const titleHeight = globalThis.LiteGraph.NODE_TITLE_HEIGHT;
    return ports.map(({ dot, index, side }) => {
      const rect = dot.getBoundingClientRect();
      return { index, side, y: (rect.top + rect.height / 2 - bounds.top) / scale - titleHeight };
    });
  }

  // The host can restore nodes before publishing window.app. Resolve the
  // canvas after its boot frame if the immediate reference is unavailable.
  const setup = requestAnimationFrame(() => {
    canvas ??= globalThis.app?.canvas;
    if (!canvas || disposed) return;
    void loadVueBridge().then(installBridge);
  });

  function installBridge(bridge) {
    if (disposed || !bridge?.store || !bridge.onFrame) return;
    const { store, onFrame } = bridge;
    stopFrame = onFrame(canvas, "update", () => {
      if (!globalThis.LiteGraph?.vueNodesMode || node.graph !== canvas.graph || node.flags?.collapsed) {
        if (view) watchView(null);
        return;
      }
      if (!view?.isConnected) {
        const nextView = document.querySelector(`${nodeSelector}[data-node-id="${CSS.escape(String(node.id))}"]`);
        if (!nextView) return;
        watchView(nextView);
      }
      if (needsLayout) {
        needsLayout = false;
        anchors = measureVuePorts();
      }

      // Vue derives wire anchors from the native row order, separately from CSS.
      let moved = false;
      for (const { index, side, y } of anchors) {
        const graphId = (node.graph.rootGraph ?? node.graph).id;
        const anchor = store.derivedSlotAnchorOf(graphId, node.id, index, side);
        if (!anchor || Math.abs(anchor.y - y) < 0.1) continue;
        anchor.y = y;
        moved = true;
      }
      if (moved) canvas.setDirty(true, true);
    });
  }

  const removed = node.onRemoved;
  node.onRemoved = function (...args) {
    disposed = true;
    cancelAnimationFrame(setup);
    stopFrame?.();
    watchView(null);
    return removed?.apply(this, args);
  };
}
