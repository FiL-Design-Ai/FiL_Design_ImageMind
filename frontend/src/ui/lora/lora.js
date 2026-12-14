import { framePaint } from "../shared/frame-colors.js";
import { activeThemeName } from "@/styles/brand";
import { panelTheme } from "@/styles/panelTheme";
import { app } from "/scripts/app.js";
import { attachLoraControls } from "./lora-controls.js";
import { watchPickerExit } from "./picker-exit.js";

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
    const pitch = graph.NODE_SLOT_HEIGHT;
    const top = (this.constructor.slot_start_y ?? 0) + .7 * pitch;
    let moved = false;
    const inputs = this.inputs.filter(slot => slot && !slot.widget);
    for (const [slots, x] of [[inputs, 2], [this.outputs, this.size[0] - 2]]) {
      slots.forEach((slot, row) => {
        if (!slot) return;
        const color = palette.getPropertyValue(`--color-datatype-${slot.type}`).trim() || "#aaa";
        slot.color_on = color;
        slot.color_off = color;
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

function attachPickerStyle(host) {
  const events = new AbortController();
  let frame;
  let clearPicker;

  // The existing row picker teleports to the body. Check its anchor before marking it.
  document.addEventListener("focusin", ({ target }) => {
    if (!(target instanceof Element) || !target.matches(".fil-combo-search")) return;
    const panel = target.closest(".fil-combo-panel");
    const trigger = host.querySelector('.fil-cycler-select-wrap .fil-combo-trigger[aria-expanded="true"]');
    if (!panel || !trigger) return;

    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (!panel.isConnected || trigger.getAttribute("aria-expanded") !== "true") return;
      const rect = trigger.getBoundingClientRect();
      const width = Number.parseFloat(panel.style.width);
      const left = rect.left + width > innerWidth - 12 ? Math.max(12, innerWidth - width - 12) : rect.left;
      const opensAbove = Math.abs(Number.parseFloat(panel.style.bottom) - (innerHeight - rect.top + 4)) < 1;
      const opensBelow = Math.abs(Number.parseFloat(panel.style.top) - (rect.bottom + 4)) < 1;
      if (Math.abs(Number.parseFloat(panel.style.left) - left) >= 1 || !(opensAbove || opensBelow)) return;
      if (panel.hasAttribute("data-fil-lora-picker")) return;
      clearPicker?.();
      panel.setAttribute("data-fil-lora-picker", opensAbove ? "above" : "below");
      const clearThisPicker = watchPickerExit(panel, () => {
        if (clearPicker === clearThisPicker) clearPicker = undefined;
      });
      clearPicker = clearThisPicker;
    });
  }, { signal: events.signal });

  return () => { events.abort(); cancelAnimationFrame(frame); clearPicker?.(); };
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
      const controller = this._filVueApps?.fil_lora_loader_view;
      if (controller) {
        controller.host.setAttribute("data-fil-lora-prototype", "");
        const detachPicker = attachPickerStyle(controller.host);
        const controls = attachLoraControls(this, controller, watchPickerExit);
        cleanups.set(this, {
          synchronize: controls.synchronize,
          dispose() { detachPicker(); controls.dispose(); },
        });
      }
      attachClassicPorts(this);
      return result;
    };
    proto.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      applyFrame(this);
      cleanups.get(this)?.synchronize();
      return result;
    };
    proto.onRemoved = function (...args) {
      cleanups.get(this)?.dispose();
      cleanups.delete(this);
      return remove?.apply(this, args);
    };
}
