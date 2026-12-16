import { setWidgetSocketParked } from "@/nodes2/parkedSocket";
import { activeThemeName } from "@/styles/brand";
import { panelTheme } from "@/styles/panelTheme";
import { useI18n } from "@/composables/useI18n";
import { isStagePreview } from "./stage-id.js";
import { classicStagePorts } from "./stage-ports.js";
import { app } from "/scripts/app.js";
import { inputConnected } from "@/nodes2/graphAccess";

// The five dedicated previews use the Segoe theme. All other nodes opt in
// through the preview property and inherit the standard Inter frame.
const dedicated = new Set(["FiLProviderLoader", "FiLOpticScanner",
  "FiLKSampler", "FiLDatasetForge", "FiLLoraLoader"]);
const segoe = '"Segoe UI Variable Text", "Segoe UI", sans-serif';
const inter = 'Inter, Arial, sans-serif';

function typography(node, special) {
  const title = node.onDrawTitleText;
  const slots = node.drawSlots;
  const face = special ? segoe : inter;
  node.onDrawTitleText = function (ctx, height, size, scale, font, selected) {
    // Easy-Use themes paint the native title immediately after this hook.
    if (globalThis.document?.body?.classList.contains("comfyui-easyuse")) return;
    if (app.canvas.low_quality) return;
    ctx.save();
    ctx.font = (special ? "14px " : "12px ") + face;
    ctx.fillStyle = selected ? "#fff" : special ? "#f5f5f5" : "#eee";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    const text = this.getTitle() + (this.pinned ? " 📌" : "");
    const limit = size[0] - 42 - (this.title_buttons ?? []).reduce((x,b) => x + (b.visible ? b.getWidth(ctx) + 2 : 0), 0);
    const chars = Array.from(text);
    while (chars.length && ctx.measureText(chars.join("") + "…").width > limit) chars.pop();
    ctx.fillText(ctx.measureText(text).width > limit ? chars.join("") + "…" : text, 32, -height + 14);
    ctx.restore();
  };
  node.drawSlots = function (ctx, options) {
    ctx.save();
    ctx.font = (special ? "11px " : "12px ") + face;
    try { return slots.call(this, ctx, options); }
    finally { ctx.restore(); }
  };
  return () => { node.onDrawTitleText = title; node.drawSlots = slots; };
}

// Match the visible widget sockets in the Vue frame, using schema keys so
// translations, widget reordering and disconnected inputs don't shift indices.
export const wireKeys = {
  FiLKSampler: "seed steps cfg sampler_name scheduler denoise eta add_noise start_at_step end_at_step keep_leftover_noise",
  FiLPrompter: "prompt", FiLLoraPrompter: "prompt triggers",
  FiLEditEncoder: "prompt reference_strength prompt_strength",
  FiLStyleMixer: "base_prompt", FiLCinemaRig: "scene_prompt",
  FiLColorWizard: "strength saturate temperature tint",
  FiLNoiseControl: "add_seed_noise seed weight",
  FiLHighResFix: "upscale_by seed hires_steps denoise",
  FiLImageDecomposer: "prompt", FiLUpscaleTileCalc: "upscale_factor tile_size tile_overlap",
  FiLUpscaleSimple: "upscale_factor tile_size tile_overlap", FiLTileAssembly: "feather_strength",
  FiLKrea2TiledDiffusion: "upscale_factor denoise prompt seed steps texture_injection",
  FiLLatentUpscalePro: "scale_by", FiLUltimateUpscale: "scale_by denoise steps cfg seed refine_strength",
  FiLShowAny: "text",
};

// LiteGraph still hit-tests hidden native widgets at their default position.
// Only these panels have no field sockets of their own. Keep the actual slots,
// connected workflow inputs and the expanded advanced rows accessible.
const panelOnly = new Set([
  "FiLProviderLoader", "FiLLoraLoader", "FiLModelCycler", "FiLModelResolution",
  "FiLNeuroCleaner", "FiLSeed", "FiLSignalSwitch", "FiLSaveImage",
]);
function guardHiddenInputs(node) {
  if (!panelOnly.has(node.type)) return () => {};
  const arrange = node.arrange;
  const byType = node.findInputByType;
  const parked = new Map();
  function hidden(slot) {
    return slot?.widget && !slot.alwaysVisible && !inputConnected(node, slot)
      && node.widgets?.some(w => w.name === slot.name && (w.hidden || w.options?.hidden));
  }
  // The host computes hover, snap and drop from three different queries.
  // Place the underlying proxy outside the panel before it measures slots.
  node.arrange = function (...args) {
    let y = this.size[1];
    for (const slot of this.inputs) {
      if (!slot.widget) continue;
      const w = this.widgets?.find(w => w.name === slot.name);
      if (!w) continue;
      const inactive = hidden(slot);
      setWidgetSocketParked(slot, inactive);
      if (inactive) {
        if (!parked.has(w)) parked.set(w, w.y);
        y += 20;
        if (w.y !== y) w.y = y;
      } else if (parked.has(w)) {
        w.y = parked.get(w);
        parked.delete(w);
      }
    }
    return arrange.apply(this, args);
  };
  // A background drop also searches all schema inputs by type.
  if (byType) node.findInputByType = function (type) {
    const match = byType.call(this, type);
    if (!hidden(match?.slot)) return match;
    const index = this.inputs.findIndex(slot => !hidden(slot) && !inputConnected(this, slot)
      && LiteGraph.isValidConnection(type, slot.type));
    if (index >= 0) return { index, slot: this.inputs[index] };
  };
  return () => {
    node.arrange = arrange;
    for (const slot of node.inputs) setWidgetSocketParked(slot, false);
    for (const [w, y] of parked) w.y = y;
    if (byType) node.findInputByType = byType;
  };
}
const footer = new Set(["FiLProviderLoader","FiLDatasetForge","FiLModelCycler",
  "FiLEditEncoder","FiLHighResFix","FiLUpscaleTileCalc","FiLUpscaleSimple","FiLPause"]);

function panelLayout(node, host, special) {
  const key = node.type;
  const widget = node.widgets.find(w => w.element === host);
  if (!widget) return () => {};
  host.dataset.filClassicPanel = special ? "segoe" : "inter";
  const wires = (wireKeys[key] ?? "").split(" ").filter(Boolean);
  const oldArrange = node.arrange;
  const compute = node.computeSize;
  const director = key === "FiLPromptDirector";
  // This growable host enforces its own minimum on every measurement.
  if (director) node.computeSize = function (...args) {
    const [width, height] = compute.apply(this, args);
    return [width, height - 7];
  };
  const serialize = node.onSerialize;
  // Do not turn the Classic-only rows into user stretch at the next load.
  node.onSerialize = function (data) {
    serialize?.call(this, data);
    if (director || !data.size || !host.style.height.endsWith("px")) return;
    const natural = Object.getPrototypeOf(this).computeSize.call(this)[1];
    data.size = [data.size[0], Math.max(natural, this.minSize?.[1] ?? 0)];
  };
  const draw = node.onDrawForeground;
  const mouse = node.onMouseDown;
  const saved = new Map();
  let frame, lastHeight, lastY, rows = [];
  let advancedOpen = false;
  const advanced = node.widgets.filter(w => w.advanced || w.options?.advanced);
  const locale = advanced.length ? useI18n().state : null;
  const advancedKeys = advanced.map(w => w.name);
  const channel = key === "FiLChannel";
  const mutedLabels = channel ? new WeakSet() : null;
  const tileCalc = key === "FiLUpscaleTileCalc";
  const originalStart = node.widgets_start_y;
  let outputLane = false;
  const twoStage = isStagePreview(node);
  const head = key === "FiLPromptDirector" ? -2 : twoStage ? -9
    : key === "FiLProviderLoader" || key === "FiLDatasetForge" ? 1
    : -9;
  const bottom = director ? 7 : channel ? 4 : twoStage ? 10
    : key === "FiLSeed" ? 17 : footer.has(key) ? 37 : 13;
  // Reserve only the frame gutters. The content height stays live when
  // a section, a textarea, a model list or a translated label changes.
  const gutter = ({
    FiLDatasetForge: -1, FiLLoraLoader: -1, FiLModelCycler: 1,
    FiLPrompter: -2, FiLLoraPrompter: -2, FiLColorWizard: 1, FiLHighResFix: -1,
    FiLNeuroCleaner: -2, FiLImageDecomposer: 1, FiLUpscaleSimple: -1,
    FiLUpscaleTileCalc: -1, FiLTileAssembly: -2, FiLKrea2TiledDiffusion: -2,
    FiLLatentUpscalePro: -2, FiLUltimateUpscale: 1, FiLPause: -2,
  })[key] ?? 0;
  function fit() {
    frame = undefined;
    if (!node.graph || node.collapsed || !host.offsetHeight || !Number.isFinite(widget.y)) return;
    if (key === "FiLTileAssembly" && node.imgs?.length) return;
    const inset = key === "FiLProviderLoader" || key === "FiLDatasetForge" || key === "FiLPromptDirector" ? 0 : widget.margin;
    const content = twoStage ? host.querySelector("[data-fil-stage-panel]") : null;
    // Vue snaps the measured body to 4px rows. Keep the same bottom
    // gutter throughout the Advanced transition and when changing modes.
    const height = content ? Math.ceil(content.offsetHeight / 4) * 4 + 1 : host.offsetHeight;
    const outputBottom = outputLane ? node.getOutputPos(node.outputs.length - 1)[1] - node.pos[1] + 6 : 0;
    const h = Math.max(outputBottom, Math.round((channel ? 0 : widget.y) + inset + height + bottom + gutter + (advancedOpen ? advanced.length * 22 : 0)));
    if (Math.abs(node.size[1] - h) > .5) {
      // The DOM host already includes user stretch. Applying it via the
      // host's setSize hook a second time would feed it back into the field.
      node.size = [node.size[0], h];
      app.canvas.setDirty(true, true);
    }
    lastHeight = h;
  }
  function schedule() {
    if (!frame) frame = requestAnimationFrame(fit);
  }
  const stagePorts = twoStage ? classicStagePorts(node,host,app.canvas)
    : wires.length ? classicStagePorts(node,host,app.canvas,wires) : null;
  node.arrange = function (...args) {
    // Match the 448px container breakpoint in preview.css. Leave the native
    // outputs where LiteGraph measured them and move only the DOM controls.
    if (tileCalc) {
      outputLane = this.size[0] >= 448 && this.outputs.length >= 16;
      host.toggleAttribute("data-fil-output-lane", outputLane);
      this.widgets_start_y = outputLane ? 73 : originalStart;
    }
    const result = oldArrange.apply(this, args);
    if (this.collapsed || !Number.isFinite(widget.y)) return result;
    rows = wires.length ? this.inputs.filter(s => wires.includes(s.name) && !stagePorts?.placed(s)) : [];
    if (channel) widget.y = 0;
    else widget.y += head + rows.length * 22;
    stagePorts?.arrange();
    if (key === "FiLChannel") {
      let row = 0;
      for (const [i, slot] of this.inputs.entries()) {
        if (slot.type === "COMFY_AUTOGROW_V3") continue;
        // The panel already prints the name. Hide only the canvas label,
        // preserving slot.label for wireless routing and workflow serialization.
        if (!mutedLabels.has(slot) && !Object.hasOwn(slot, "renderingLabel")) {
          Object.defineProperty(slot, "renderingLabel", { configurable: true, value: "" });
          mutedLabels.add(slot);
        }
        // 6px padding, 32px rows and 5px gaps. Avoid layout reads per draw.
        slot.pos = [2, widget.margin + 22 + 37 * row++];
        this._measureSlot(slot, i, true);
      }
    }
    for (const [i,s] of this.inputs.entries()) {
      if (footer.has(key) && advancedKeys.includes(s.name)) {
        if (!saved.has(s)) saved.set(s, s.alwaysVisible);
        s.alwaysVisible = advancedOpen;
        if (advancedOpen) {
          s.pos = [2, this.size[1] - 35 - (advanced.length - 1 - advancedKeys.indexOf(s.name)) * 22];
          this._measureSlot(s, i, true);
          continue;
        }
      }
      if (!rows.includes(s)) continue;
      if (!saved.has(s)) saved.set(s, s.alwaysVisible);
      const row = rows.indexOf(s);
      s.alwaysVisible = row >= 0;
      if (row >= 0) {
        s.pos = [2, widget.y - (rows.length - row)*22 + 11];
        this._measureSlot(s, i, true);
      }
    }
    if (lastHeight !== this.size[1] || lastY !== widget.y) schedule();
    lastY = widget.y;
    return result;
  };
  if (wires.length || footer.has(key)) {
    node.onDrawForeground = function (ctx,...args) {
      draw?.call(this,ctx,...args);
      if (this.collapsed || app.canvas.low_quality || !Number.isFinite(widget.y)) return;
      ctx.save();
      if (footer.has(key)) {
        const y = this.size[1] - 24;
        ctx.fillStyle = panelTheme(activeThemeName()).header;
        ctx.beginPath();
        const footerWidth = this.size[0] - (outputLane ? 112 : 0);
        ctx.roundRect(0,y,footerWidth,24,[0,0,8,8]);
        ctx.fill();
        ctx.fillStyle = "#bcbcbc";
        ctx.textBaseline = "middle";
        ctx.textAlign = "center";
        ctx.font = "12px " + inter;
        const ru = locale?.lang === "ru";
        const text = ru ? (advancedOpen ? "Скрыть расширенные входные данные" : "Показать расширенные входные данные")
          : (advancedOpen ? "Hide advanced inputs" : "Show advanced inputs");
        ctx.fillText(text + (advancedOpen ? "  ▴" : "  ▾"),footerWidth/2,y+12);
        if (advancedOpen) {
          ctx.textAlign = "left";
          advanced.forEach((w,i) => ctx.fillText(w.label || w.name.replaceAll("_"," "),12,y-11-(advanced.length-1-i)*22,footerWidth-24));
        }
      }
      ctx.fillStyle = "#bcbcbc";
      ctx.font = "11px " + inter;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      rows.forEach(s => ctx.fillText(s.label || s.localized_name || s.name,12,s.pos[1]));
      ctx.restore();
    };
    node.onMouseDown = function (e,pos,...rest) {
      if (!this.collapsed && footer.has(key) && e.button === 0 && pos[1] >= this.size[1]-24 && pos[0]<this.size[0]-(outputLane ? 112 : 16)) {
        advancedOpen = !advancedOpen;
        schedule();
        return true;
      }
      return mouse?.call(this,e,pos,...rest);
    };
  }
  const observer = new ResizeObserver(schedule);
  if (isStagePreview(node)) observer.observe(host.querySelector("[data-fil-stage-panel]") ?? host);
  observer.observe(host);
  node.arrange();
  schedule();
  return () => {
    if (mutedLabels) {
      for (const slot of node.inputs ?? []) if (mutedLabels.has(slot)) delete slot.renderingLabel;
    }
    stagePorts?.dispose();
    observer.disconnect();
    cancelAnimationFrame(frame);
    delete host.dataset.filClassicPanel;
    if (tileCalc) {
      host.removeAttribute("data-fil-output-lane");
      node.widgets_start_y = originalStart;
    }

    node.arrange = oldArrange;
    node.onSerialize = serialize;
    if (director) node.computeSize = compute;
    if (wires.length || footer.has(key)) { node.onDrawForeground = draw; node.onMouseDown = mouse; }
    for (const [s,v] of saved) s.alwaysVisible = v;
  };
}

// Classic draws sampler images on the canvas below the controls. A later
// panel measurement (including leaving the viewport) must keep that space.
function keepClassicPreview(node) {
  const setSize = node.setSize;
  node.setSize = function (size, ...args) {
    const dragging = app.canvas.resizing_node?.id === this.id;
    const image = this.imgs?.length;
    if (dragging || (image && this.properties?.filClassicPreviewExtra)) {
      const min = this.computeSize()[1];
      if (dragging && image && this.properties) {
        this.properties.filClassicPreviewExtra = Math.max(0, size[1] - min);
      }
      const extra = image ? this.properties?.filClassicPreviewExtra : 0;
      if (Number.isFinite(extra)) size = [size[0], min + extra];
    }
    return setSize.call(this, size, ...args);
  };
  return () => { node.setSize = setSize; };
}

export function classicPresentation(node) {
  const sampler = node.type === "FiLKSampler";
  if (!LiteGraph.vueNodesMode && sampler) {
    // Keep the original panel's sizing, typography and native arrange pass.
    const restoreResize = keepClassicPreview(node);
    let panel, ports, arrange;
    function detach() {
      if (!ports) return;
      node.arrange = arrange;
      ports.dispose();
      ports = null;
    }
    return {
      sync() {
        const host = Object.values(node._filVueApps ?? {}).find(v=>v.host)?.host;
        const next = host?.querySelector(".fil-ks-root");
        if (next === panel) return;
        detach();
        panel = next;
        if (!panel) return;
        ports = classicStagePorts(node, host, app.canvas, wireKeys[node.type].split(" "));
        arrange = node.arrange;
        node.arrange = function (...args) {
          const result = arrange.apply(this, args);
          ports.arrange();
          return result;
        };
      },
      dispose() { detach(); restoreResize(); },
    };
  }
  if (LiteGraph.vueNodesMode) return;
  const restoreHitTest = guardHiddenInputs(node);
  if (node.type === "FiLSaveImage") return { sync() {}, dispose: restoreHitTest };
  const restoreResize = node.type === "FiLTileAssembly" ? keepClassicPreview(node) : null;
  const special = dedicated.has(node.type);
  const reset = typography(node, special);
  let host, detach;
  return {
    sync() {
      if (["FiLOpticScanner","FiLKSampler"].includes(node.type)) return;
      const next = Object.values(node._filVueApps ?? {}).find(v=>v.host)?.host;
      if (next === host) return;
      detach?.();
      host = next;
      detach = host && panelLayout(node, host, special);
    },
    dispose() { detach?.(); restoreResize?.(); restoreHitTest(); reset(); },
  };
}
