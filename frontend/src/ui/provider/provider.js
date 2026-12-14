import { framePaint } from "../shared/frame-colors.js";
import { activeThemeName } from "@/styles/brand";
import { panelTheme } from "@/styles/panelTheme";
import { app } from "/scripts/app.js";
import { attachProviderMotion } from "./provider-motion.js";

const motion = new WeakMap();
const portInset = 2;

function applyFrame(node) {
  Object.assign(node, framePaint());
}

function attachClassicPorts(node) {
  const arrange = node.arrange;
  node.arrange = function (...args) {
    const liteGraph = globalThis.LiteGraph;
    if (!liteGraph || liteGraph.vueNodesMode || this.flags?.collapsed) return arrange.apply(this, args);

    // Keep the output indices and move the native ports to the edge of the frame.
    // Classic draws connections behind the node, so the dots overlap the edge.
    const palette = getComputedStyle(app.canvas.canvas);
    const pitch = liteGraph.NODE_SLOT_HEIGHT;
    const firstY = (this.constructor.slot_start_y ?? 0) + 0.7 * pitch;
    const x = this.size[0] - portInset;
    let moved = false;
    this.outputs.forEach((slot, index) => {
      const color = palette.getPropertyValue(`--color-datatype-${slot.type}`).trim() || "#aaa";
      slot.color_on = color;
      slot.color_off = color;
      const y = firstY + index * pitch;
      if (slot.pos?.[0] === x && slot.pos[1] === y) return;
      slot.pos = [x, y];
      moved = true;
    });
    const result = arrange.apply(this, args);
    if (moved) app.canvas.setDirty(true, true);
    return result;
  };
}

export function install(nodeType) {
    const prototype = nodeType.prototype;
    const create = prototype.onNodeCreated;
    const configure = prototype.onConfigure;
    const remove = prototype.onRemoved;
    prototype.onDrawTitleBar = function (ctx, height, size) {
      ctx.save();
      ctx.fillStyle = panelTheme(activeThemeName()).header;
      ctx.beginPath();
      ctx.roundRect(0, -height, size[0], height, this.collapsed ? [8] : [8, 8, 0, 0]);
      ctx.fill();
      ctx.restore();
    };
    prototype.onNodeCreated = function (...args) {
      const result = create?.apply(this, args);
      applyFrame(this);
      const host = this._filVueApps?.fil_provider_view?.host;
      if (host) {
        host.setAttribute("data-fil-provider-prototype", "");
        motion.set(this, attachProviderMotion(host, this));
      }
      attachClassicPorts(this);
      return result;
    };
    prototype.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      applyFrame(this);
      motion.get(this)?.refresh();
      return result;
    };
    prototype.onRemoved = function (...args) {
      motion.get(this)?.dispose();
      motion.delete(this);
      return remove?.apply(this, args);
    };
}
