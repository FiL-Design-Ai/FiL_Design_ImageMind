import { framePaint } from "../shared/frame-colors.js";
import { activeThemeName } from "@/styles/brand";
import { panelTheme } from "@/styles/panelTheme";
import { app } from "/scripts/app.js";
import { attachDatasetDockedInputs } from "./dataset-docked-inputs.js";
import { createSectionHeight } from "./section-height.js";

const cleanups = new WeakMap();

function applyFrame(node) {
  Object.assign(node, framePaint());
}

function attachClassicPorts(node) {
  const arrange = node.arrange;
  node.arrange = function (...args) {
    const graph = globalThis.LiteGraph;
    if (!graph || graph.vueNodesMode || this.collapsed) return arrange.apply(this, args);

    const palette = getComputedStyle(app.canvas.canvas);
    for (const slot of this.slots) {
      if (!slot) continue;
      const color = palette.getPropertyValue(`--color-datatype-${slot.type}`).trim() || "#aaa";
      slot.color_on = color;
      slot.color_off = color;
    }
    const inputs = this.inputs.filter(slot => slot && !slot.widget);
    const pitch = graph.NODE_SLOT_HEIGHT;
    const top = (this.constructor.slot_start_y ?? 0) + .7 * pitch;
    let moved = false;
    for (const [slots, x] of [[inputs, 2], [this.outputs, this.size[0] - 2]]) {
      slots.forEach((slot, row) => {
        if (!slot) return;
        const y = top + row * pitch;
        if (slot.pos?.[0] === x && slot.pos[1] === y) return;
        slot.pos = [x, y];
        moved = true;
      });
    }
    const result = arrange.apply(this, args);
    if (moved) app.canvas.setDirty(true, true);
    return result;
  };
}

function attachDatasetMotion(host) {
  const events = new AbortController();
  const section = createSectionHeight();
  let watchComboClose;
  void import("../shared/preview-controls.js").then(module => {
    watchComboClose = module.watchComboClose;
  }).catch(() => undefined);
  void import("../shared/preview-select.js").then(({ attachSelects }) => {
    if (!events.signal.aborted) attachSelects(host, events.signal);
  }).catch(() => undefined);
  let frame;
  let detachClose;
  function onOpen(event) {
    if (!(event.target instanceof Element) || !event.target.closest('.fil-combo-trigger[aria-expanded="false"]')) return;
    if (event.type === "keydown" && !["Enter", " ", "ArrowDown"].includes(event.key)) return;
    const existing = new Set(document.querySelectorAll(".fil-combo-panel"));
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const panel = [...document.querySelectorAll(".fil-combo-panel")].find(el => !existing.has(el));
      if (!panel) return;
      detachClose?.();
      panel.setAttribute("data-fil-dataset-picker", "");
      detachClose = watchComboClose?.(panel, Boolean(panel.style.bottom && panel.style.bottom !== "auto"));
    });
  }
  const options = { capture: true, signal: events.signal };
  host.addEventListener("click", onOpen, options);
  host.addEventListener("keydown", onOpen, options);
  host.addEventListener("click", event => {
    const header = event.target.closest?.(".fil-w-section");
    if (header) section.change(header.closest(".fil-ds-group"));
  }, options);
  return () => {
    events.abort();
    cancelAnimationFrame(frame);
    detachClose?.();
    section.cancel();
  };
}

export function install(nodeType) {
    const proto = nodeType.prototype;
    const create = proto.onNodeCreated;
    const configure = proto.onConfigure;
    const remove = proto.onRemoved;
    proto.onDrawTitleBar = function (ctx, height, size) {
      ctx.save();
      ctx.fillStyle = panelTheme(activeThemeName()).header;
      ctx.beginPath();
      ctx.roundRect(0, -height, size[0], height, this.collapsed ? [8] : [8, 8, 0, 0]);
      ctx.fill();
      ctx.restore();
    };
    proto.onNodeCreated = function (...args) {
      const result = create?.apply(this, args);
      applyFrame(this);
      attachClassicPorts(this);
      const host = this._filVueApps?.fil_dataset_forge_view?.host;
      if (host) {
        host.setAttribute("data-fil-dataset-prototype", "");
        const stopMotion = attachDatasetMotion(host);
        const stopDocking = attachDatasetDockedInputs(this, host, app.canvas);
        cleanups.set(this, () => { stopMotion(); stopDocking(); });
      }
      return result;
    };
    proto.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      applyFrame(this);
      return result;
    };
    proto.onRemoved = function (...args) {
      cleanups.get(this)?.();
      cleanups.delete(this);
      return remove?.apply(this, args);
    };
}
