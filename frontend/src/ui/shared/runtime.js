import { framePaint } from "../shared/frame-colors.js";
import { activeThemeName } from "@/styles/brand";
import { panelTheme } from "@/styles/panelTheme";
import { usePanelText } from "@/composables/usePanelText";
import { watch } from "vue";
import { inputConnected } from "@/nodes2/graphAccess";
import { FIL_SLOT_COLORS } from "@/nodes2/slotTypeColors";
import { isModern } from "../mode.js";
import { isStagePreview } from "./stage-id.js";
import { app } from "/scripts/app.js";
import { classicPresentation, wireKeys } from "./classic-presentation.js";
import { dockChannel } from "./channel-ports.js";
import { attachTwoStage } from "./two-stage.js";
import { attachTwoStageSnapGuide } from "./two-stage-snap-guide.js";
import { dockStagePorts } from "./stage-ports.js";
import { attachPreviewControls } from "./preview-controls.js";
import { attachModelCyclerCatalog } from "./model-cycler-catalog.js";
import { attachPromptDirectorPreview } from "./prompt-director-preview.js";
import { trackPromptSourceNavigation } from "./prompt-director-source.js";
import { attachSelects } from "./preview-select.js";
import { attachRubber } from "./rubber.js";
import { attachListIcons } from "./list-icons.js";

const effects = new Map();
const previewRoots = [
  "[data-fil-ui-preview-host]", ".fil-review-scanner", "[data-fil-dataset-prototype]",
  "[data-fil-lora-prototype]", "[data-fil-provider-prototype]",
  ".fil-ks-root.is-modern", ".fil-ksampler-classic-seed",
  "[data-fil-lora-picker]", "[data-fil-provider-picker]",
].join(",");

function syncEffects() {
  const roots = new Set(document.querySelectorAll(previewRoots));
  for (const [host, events] of effects) {
    if (roots.has(host)) continue;
    events.abort();
    effects.delete(host);
  }
  for (const host of roots) {
    if (effects.has(host)) continue;
    const events = new AbortController();
    effects.set(host, events);
    attachRubber(host, events.signal);
    attachListIcons(host, events.signal);
  }
}

// Vue teleports the dialog outside its node. Only tag a newly opened sibling
// from this interaction, never another graph's existing modal.
function markPreviewDialog(event) {
  if (!event.target.closest?.("[data-fil-ui-preview-host], [data-fil-review-compact], [data-fil-ui-dialog], [data-fil-provider-picker]")) return;
  const selector = "body > .fil-modal-backdrop, body > .fb-backdrop";
  const existing = new Set(document.querySelectorAll(selector));
  requestAnimationFrame(() => {
    for (const dialog of document.querySelectorAll(selector)) {
      if (!existing.has(dialog)) dialog.dataset.filUiDialog = "";
    }
  });
}

const standaloneSelects = new Map();
function syncStandaloneSelects() {
  for (const [host, events] of standaloneSelects) {
    if (host.isConnected) continue;
    events.abort();
    standaloneSelects.delete(host);
  }
  for (const host of document.querySelectorAll("[data-fil-lora-prototype], .fil-review-scanner, .fil-ks-root.is-modern")) {
    if (standaloneSelects.has(host)) continue;
    const events = new AbortController();
    attachSelects(host, events.signal);
    standaloneSelects.set(host, events);
  }
}

const active = new Map();
const classic = new Map();
let scheduled;
let promptSourceContext;

const dedicated = new Set(["FiLProviderLoader", "FiLOpticScanner", "FiLDatasetForge", "FiLLoraLoader"]);
function isPreview(node) {
  return isModern(node.type) && !dedicated.has(node.type);
}

// The growable widget infers user stretch on its first measurement. At
// that point Krea's prompt or the sampler stages may still be mounting.
// Reconcile once against the settled minimum, using the original box.
const restoredHeights = new WeakMap();
function restorePanelHeight(node, host) {
  const saved = restoredHeights.get(node);
  if (saved == null || !LiteGraph.vueNodesMode) return;
  let frame;
  const observer = new ResizeObserver(measure);
  function stop() {
    observer.disconnect();
    cancelAnimationFrame(frame);
  }
  function measure() {
    cancelAnimationFrame(frame);
    if (!host.offsetHeight || !host.style.height.endsWith("px")) return;
    const minimum = node.computeSize()[1];
    frame = requestAnimationFrame(() => {
      if (!host.isConnected || !node.graph || !host.offsetHeight) return;
      if (minimum !== node.computeSize()[1]) return measure();
      stop();
      restoredHeights.delete(node);
      const height = Math.max(minimum, saved);
      if (node.size[1] > height + .5) {
        node.setSize([node.size[0], height]);
        app.canvas.setDirty(true, true);
      }
    });
  }
  observer.observe(host);
  return stop;
}

function attachClassicPorts(node) {
  const arrange = node.arrange;
  const owned = new Map();
  // Autogrow's schema placeholder is not a wire target. Keep its index intact.
  const templates = new Map();
  const hitTest = node.getSlotInPosition;
  if (node.type === "FiLChannel" && hitTest) {
    node.getSlotInPosition = function (x, y) {
      const hit = hitTest.call(this, x, y);
      if (!templates.has(hit?.input)) return hit;
      // LiteGraph tests schema order, so its invisible first row can win
      // the hit test even though value0 is the visible socket here.
      for (const [slot, input] of this.inputs.entries()) {
        if (templates.has(input)) continue;
        const link_pos = this.getInputPos(slot);
        if (Math.abs(x - link_pos[0]) < 10 && Math.abs(y - link_pos[1]) < 10)
          return { input, slot, link_pos };
      }
      return null;
    };
  }
  const update = () => {
    if (globalThis.LiteGraph?.vueNodesMode || node.collapsed || !app.canvas?.canvas) return;
    const palette = getComputedStyle(app.canvas.canvas);
    const pitch = globalThis.LiteGraph.NODE_SLOT_HEIGHT;
    const top = (node.constructor.slot_start_y ?? 0) + .7 * pitch;
    for (const [slots, input] of [[node.inputs, true], [node.outputs, false]]) {
      const visible = slots?.filter(slot => {
        if (!slot || slot.widget || slot.hidden) return false;
        if (node.type !== "FiLChannel" || slot.type !== "COMFY_AUTOGROW_V3" || (input && inputConnected(node, slot))) return true;
        if (!templates.has(slot)) {
          templates.set(slot, [slot.draw, slot.isValidTarget]);
          slot.draw = () => {};
          slot.isValidTarget = () => false;
        }
        return false;
      }) ?? [];
      visible.forEach((slot, row) => {
        const previous = owned.get(slot);
        const x = input ? 2 : node.size[0] - 2;
        const savedPreviewPosition = slot.pos?.[0] === x;
        if (slot.pos && slot.pos !== previous?.position && !savedPreviewPosition &&
            !(isStagePreview(node) && !input)) return;
        const state = previous ?? {
          originalPos: savedPreviewPosition ? undefined : slot.pos,
          colorOn: slot.color_on,
          colorOff: slot.color_off,
        };
        const color = palette.getPropertyValue(`--color-datatype-${slot.type}`).trim();
        if (color && node.type !== "FiLChannel") {
          slot.color_on = color;
          slot.color_off = color;
        }
        const y = top + row * pitch;
        if (!Number.isFinite(y)) return;
        if (slot.pos?.[0] !== x || slot.pos[1] !== y) slot.pos = [x, y];
        state.position = slot.pos;
        owned.set(slot, state);
      });
    }
  };
  node.arrange = function (...args) {
    update();
    return arrange?.apply(this, args);
  };
  update();
  return () => {
    node.arrange = arrange;
    if (node.type === "FiLChannel" && hitTest) node.getSlotInPosition = hitTest;
    for (const [slot, methods] of templates) [slot.draw, slot.isValidTarget] = methods;
    for (const [slot, state] of owned) {
      if (slot.pos === state.position) slot.pos = state.originalPos;
      slot.color_on = state.colorOn;
      slot.color_off = state.colorOff;
    }
  };
}

function attachWireRows(frame, node) {
  if (node.type === "FiLChannel" && LiteGraph.vueNodesMode)
    return dockChannel(frame, node, app.canvas);
  if (isStagePreview(node) && LiteGraph.vueNodesMode)
    return dockStagePorts(frame, node, app.canvas);
  const fields = wireKeys[node.type];
  if (fields && LiteGraph.vueNodesMode)
    return dockStagePorts(frame, node, app.canvas, fields.split(" "));
}

function photoStatus(node) {
  const tr = usePanelText();
  const missing = node.inputs.filter(slot => !inputConnected(node, slot)).map(slot => slot.name);
  return { connected: !missing.length, text: missing.length ? tr("Connect ", "Подключи ") + missing.join(" + ") : tr("Inputs connected", "Входы подключены") };
}

function attachClassicFrame(node) {
  const title = node.onDrawTitleBar;
  const foreground = node.onDrawForeground;
  node.onDrawTitleBar = function (ctx, height, size) {
    ctx.save();
    ctx.fillStyle = panelTheme(activeThemeName()).header;
    ctx.beginPath();
    ctx.roundRect(0, -height, size[0], height, this.collapsed ? [8] : [8, 8, 0, 0]);
    ctx.fill();
    ctx.restore();
  };
  if (node.type === "FiLPhotoReconstruction") {
    if (!LiteGraph.vueNodesMode) {
      const height = Math.max(node.inputs.length, node.outputs.length) * LiteGraph.NODE_SLOT_HEIGHT + 56;
      if (node.size[1] < height) node.setSize([node.size[0], height]);
    }
    node.onDrawForeground = function (ctx, ...args) {
      foreground?.call(this, ctx, ...args);
      if (this.collapsed || app.canvas.low_quality) return;
      const status = photoStatus(this);
      const y = Math.max(this.inputs.length, this.outputs.length) * LiteGraph.NODE_SLOT_HEIGHT + 8;
      ctx.save();
      ctx.fillStyle = framePaint().color;
      ctx.beginPath();
      ctx.roundRect(12, y, this.size[0] - 24, 38, 6);
      ctx.fill();
      ctx.fillStyle = framePaint().boxcolor;
      ctx.font = "12px system-ui, sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const prefix = "Gemini · ";
      const x = 22 + ctx.measureText(prefix).width;
      ctx.fillText(prefix, 22, y + 19);
      if (!status.connected) ctx.fillStyle = "#ccc";
      ctx.fillText(status.text, x, y + 19, this.size[0] - x - 22);
      ctx.restore();
    };
  }
  return () => {
    node.onDrawTitleBar = title;
    if (node.type === "FiLPhotoReconstruction") node.onDrawForeground = foreground;
  };
}

function mount(node) {
  const colors = [node.color, node.bgcolor, node.boxcolor];
  const detachFrame = attachClassicFrame(node);
  Object.assign(node, framePaint());
  const samplerOwnsPorts = node.type === "FiLKSampler";
  const framePorts = samplerOwnsPorts ? () => {} : attachClassicPorts(node);
  const hosts = new Map();
  let stage;
  let frame;
  let wires;
  let status;
  const previousConnections = node.onConnectionsChange;
  function connectionsChanged(...args) {
    schedule();
    return previousConnections?.apply(this, args);
  }
  if (node.type === "FiLPhotoReconstruction" || isStagePreview(node) || wireKeys[node.type])
    node.onConnectionsChange = connectionsChanged;
  return {
    sync() {
      const current = new Set(Object.values(node._filVueApps ?? {}).map(controller => controller.host).filter(Boolean));
      for (const [host, dispose] of hosts) {
        if (!current.has(host)) { dispose(); hosts.delete(host); }
      }
      for (const host of current) {
        if (hosts.has(host)) continue;
        host.dataset.filUiPreviewHost = "";
        const sampler = isStagePreview(node) && node._filVueApps?.fil_two_stage_sampler_view;
        if (sampler?.host === host) stage = attachTwoStage(node, host, sampler);
        const detachSnapGuide = sampler?.host === host ? attachTwoStageSnapGuide(app.canvas, node, host) : null;
        const detach = stage || samplerOwnsPorts ? null : attachPreviewControls(host, node);
        const cancelHeight = restorePanelHeight(node, host);
        const cycler = node.type === "FiLModelCycler" ? node._filVueApps?.fil_cycler_view : null;
        const detachCatalog = cycler?.host === host ? attachModelCyclerCatalog(host, node, cycler.state.nodeState) : null;
        const director = node.type === "FiLPromptDirector" ? node._filVueApps?.fil_prompt_director_view : null;
        const detachDirector = director?.host === host ? attachPromptDirectorPreview(host, node, director, app.canvas, promptSourceContext) : null;
        hosts.set(host, () => {
          detachSnapGuide?.();
          cancelHeight?.();
          detachDirector?.();
          detachCatalog?.();
          stage?.dispose();
          stage = undefined;
          detach?.();
          delete host.dataset.filUiPreviewHost;
        });
      }
      stage?.sync();
      const next = [...current].map(host => host.closest(".lg-node")).find(Boolean)
        ?? document.querySelector(`.lg-node[data-node-id="${CSS.escape(String(node.id))}"][data-node-type="${CSS.escape(node.type)}"]`);
      if (frame !== next) {
        status?.remove();
        status = undefined;
        wires?.dispose();
        if (frame) delete frame.dataset.filUiPreviewFrame;
        frame = next;
        if (frame) frame.dataset.filUiPreviewFrame = node.type;
        wires = frame && current.size ? attachWireRows(frame, node) : undefined;
      }
      if (frame && node.type === "FiLPhotoReconstruction") {
        const body = frame.querySelector('[data-part="node-body"]');
        // Nodes 2.0 replaces the body on expand, keeping the outer frame.
        // Reattach the same status, including its connection state.
        if (body && status?.parentElement !== body) {
          if (!status) {
            status = document.createElement("div");
            status.className = "fil-ui-photo-status";
            status.setAttribute("role", "status");
          }
          body.append(status);
        }
        if (status) {
          const { text, connected } = photoStatus(node);
          if (status.textContent !== text) status.textContent = text;
          status.toggleAttribute("data-connected", connected);
        }
      }
      if (frame && current.size && !wires) wires = attachWireRows(frame, node);
      wires?.sync();
    },
    dispose() {
      if (node.onConnectionsChange === connectionsChanged) node.onConnectionsChange = previousConnections;
      status?.remove();
      for (const dispose of hosts.values()) dispose();
      if (frame) delete frame.dataset.filUiPreviewFrame;
      wires?.dispose();
      framePorts();
      detachFrame();
      [node.color, node.bgcolor, node.boxcolor] = colors;
    },
  };
}

// The host can arrive after nodeCreated, and can be replaced on reload.
function refresh() {
  scheduled = undefined;
  syncStandaloneSelects();
  // The host can replace its palette after startup. Scope the pack colours
  // to our own Vue frames, including dedicated panels outside mount().
  if (LiteGraph.vueNodesMode) {
    for (const frame of document.querySelectorAll(".lg-node[data-node-type]")) {
      if (!isModern(frame.dataset.nodeType) || frame.hasAttribute("data-fil-modern-frame")) continue;
      frame.setAttribute("data-fil-modern-frame", "");
      if (hasNativePreview(frame)) {
        const height = app.canvas.graph?.getNodeById(frame.dataset.nodeId)?.properties?.filPreviewHeight;
        if (Number.isFinite(height)) frame.style.setProperty("--fil-preview-height", height + "px");
      }
      for (const [type, color] of Object.entries(FIL_SLOT_COLORS))
        frame.style.setProperty("--color-datatype-" + type, color);
    }
  }
  const nodes = app.canvas?.graph?._nodes ?? app.graph?._nodes ?? [];
  const current = new Set(nodes.filter(isPreview));
  for (const [node, controller] of classic) {
    if (!LiteGraph.vueNodesMode && nodes.includes(node) && (current.has(node) || !controller.optIn)) continue;
    controller.dispose();
    classic.delete(node);
  }
  for (const [node, controller] of active) {
    if (current.has(node)) continue;
    controller.dispose();
    active.delete(node);
  }
  for (const node of current) {
    if (!active.has(node)) active.set(node, mount(node));
    active.get(node).sync();
  }
  syncEffects();
  if (!LiteGraph.vueNodesMode) for (const node of nodes) {
    if (!isModern(node.type)) continue;
    if (!classic.has(node)) {
      const controller = classicPresentation(node);
      if (controller) classic.set(node, { ...controller, optIn: current.has(node) });
    }
    classic.get(node)?.sync();
  }

}


function schedule() {
  if (scheduled === undefined) scheduled = requestAnimationFrame(refresh);
}

function hasNativePreview(frame) {
  return frame?.dataset.nodeType === "FiLKSampler" || frame?.dataset.nodeType === "FiLTileAssembly";
}

// Keep the image area separate from the fixed control rows above it.
function nativePreviewPanel(frame) {
  if (!hasNativePreview(frame)) return;
  const preview = frame.querySelector(".image-preview");
  const node = app.canvas.graph?.getNodeById(frame.dataset.nodeId);
  if (!preview?.offsetHeight || !node?.properties) return;
  let height = preview.offsetHeight;
  return {
    stretch: () => height,
    resizePanel(px) {
      height = Math.max(220, px);
      node.properties.filPreviewHeight = height;
      frame.style.setProperty("--fil-preview-height", height + "px");
    },
  };
}

// Nodes 2.0 writes the frame directly, bypassing LiteGraph.setSize.
// Follow its bottom grip in graph units and let core handle width and undo.
function followPanelResize(event) {
  if (event.button !== 0) return;
  const grip = event.target.closest?.(".fil-sa-grow .fil-w-resize-grip");
  const corner = event.target.closest?.('[data-corner="SE"],[data-corner="SW"]');
  if (!grip && !corner) return;
  const frame = corner?.closest(".lg-node");
  const host = grip?.closest("[data-fil-growable]") ?? frame?.querySelector("[data-fil-growable]");
  const panel = host?.filResize ?? nativePreviewPanel(frame);
  if (!panel) return;
  if (grip) {
    event.preventDefault();
    event.stopPropagation();
    grip.setPointerCapture(event.pointerId);
  }
  const box = host ?? frame;
  const scale = box.getBoundingClientRect().width / box.offsetWidth;
  const start = panel.stretch();
  const controller = new AbortController();
  const options = { capture: true, signal: controller.signal };
  function move(e) {
    if (e.pointerId !== event.pointerId) return;
    const next = Math.max(0, start + Math.round((e.clientY - event.clientY) / scale));
    if (next !== panel.stretch()) panel.resizePanel(next);
  }
  function stop(e) {
    if (e.pointerId !== event.pointerId) return;
    controller.abort();
    if (e.type === "pointerup") move(e);
  }
  window.addEventListener("pointermove", move, options);
  window.addEventListener("pointerup", stop, options);
  window.addEventListener("pointercancel", stop, options);
  window.addEventListener("blur", () => controller.abort(), { signal: controller.signal });
}

export const panelRuntime = {
  name: "FiL.PanelRuntime",
  setup() {
    window.addEventListener("pointerdown", followPanelResize, true);
    document.addEventListener("dblclick", event => {
      const grip = event.target.closest?.(".fil-sa-grow .fil-w-resize-grip");
      grip?.closest("[data-fil-growable]")?.filResize?.resizePanel(0);
    }, true);
    document.addEventListener("click", markPreviewDialog, true);
    promptSourceContext = trackPromptSourceNavigation(app.canvas);
    const tr = usePanelText();
    watch(() => tr("en", "ru"), () => {
      app.canvas?.setDirty(true, true);
      schedule();
    });
    document.addEventListener("fil-panel-theme", schedule);
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    schedule();
  },
  nodeCreated: schedule,
  loadedGraphNode(node) {
    if (isPreview(node) && LiteGraph.vueNodesMode && node.type === "FiLKrea2TiledDiffusion"
        && node.properties?.filPanelStretch == null) {
      restoredHeights.set(node, node.size[1]);
    }
    schedule();
  },
  afterConfigureGraph: schedule,
};
