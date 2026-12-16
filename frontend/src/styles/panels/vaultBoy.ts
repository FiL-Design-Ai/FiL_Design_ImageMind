import type { NodeId } from "../../api/contracts";

// Each sheet holds two rows of four scenes in reading order.
export const vaultSheets = {
  "generation-5bea818e.png": [
    "FiLSeed", "FiLKSampler", "FiLTwoStageSamplerV2", "FiLNoiseControl",
    "FiLOpticScanner", "FiLPhotoReconstruction", "FiLNeuroCleaner", "FiLSaveImage",
  ],
  "upscale-394369f6.png": [
    "FiLUpscaleTileCalc", "FiLUpscaleSimple", "FiLTileAssembly", "FiLHighResFix",
    "FiLKrea2TiledDiffusion", "FiLLatentUpscalePro", "FiLUltimateUpscale", "FiLModelResolution",
  ],
  "models-0f710034.png": [
    "FiLProviderLoader", "FiLSignalSwitch", "FiLChannel", "FiLModelCycler",
    "FiLLoraLoader", "FiLDatasetForge", "FiLShowAny", "FiLPause",
  ],
  "prompt-4ac2e02c.png": [
    "FiLPrompter", "FiLPromptDirector", "FiLLoraPrompter", "FiLEditEncoder",
    "FiLImageDecomposer", "FiLStyleMixer", "FiLCinemaRig", "FiLColorWizard",
  ],
} satisfies Record<string, NodeId[]>;

const portraits = new Map<string, { url: string; position: string }>();
for (const [file, ids] of Object.entries(vaultSheets)) {
  ids.forEach((id, i) => {
    // Two drawings on the second sheet extend a little beyond the cell boundary.
    const x = id === "FiLKrea2TiledDiffusion" ? 1 : id === "FiLLatentUpscalePro" ? 34.14 : (i % 4) * 100 / 3;
    portraits.set(id, {
      url: 'url("' + import.meta.env.BASE_URL + 'vault-boy/' + file + '")',
      position: x + "% " + (i < 4 ? 0 : 100) + "%",
    });
  });
}

interface LabelBounds { left: number; right: number; top: number; bottom: number }

// Prefer the largest centred square. A long port name need only constrain the
// rows it actually occupies. Never change the order or positions of the ports.
export function fitPortrait(width: number, height: number, labels: LabelBounds[]) {
  let best = { x: 0, y: 0, size: 0, score: -Infinity };
  for (let size = Math.min(142, Math.floor(height)); size >= 45 && size > best.score; size -= 2) {
    for (let y = 0; y <= height - size; y += 2) {
      let left = 7, right = width - 7;
      for (const label of labels) {
        if (label.bottom + 2 <= y || label.top >= y + size + 2) continue;
        if (label.left < width / 2) left = Math.max(left, label.right + 2);
        else right = Math.min(right, label.left - 2);
      }
      if (right - left < size) continue;
      const x = Math.max(left, Math.min((width - size) / 2, right - size));
      const score = size - Math.abs(x + size / 2 - width / 2) * .42 - Math.abs(y + size / 2 - height / 2) * .13;
      if (score > best.score) best = { x, y, size, score };
    }
  }
  return best;
}

function attach(frame: HTMLElement, host: HTMLElement, slots: HTMLElement | null, type: string) {
  const image = portraits.get(type)!;
  const screen = document.createElement("div");
  screen.className = "fil-vault-screen";
  screen.setAttribute("aria-hidden", "true");
  const art = document.createElement("div");
  art.style.backgroundImage = image.url;
  art.style.backgroundPosition = image.position;
  screen.append(art);
  if (slots) slots.append(screen);
  else host.prepend(screen); // Channel has only dynamic widget sockets.

  function layout() {
    if (!screen.isConnected || !host.offsetWidth) return;
    // DOMRects include the canvas zoom. Convert back to node-local pixels.
    const rect = host.getBoundingClientRect();
    const scale = rect.width / host.offsetWidth;
    if (!scale) return;
    const labels = Array.from(host.querySelectorAll<HTMLElement>('[data-part="slot-label"]'), label => {
      const box = label.getBoundingClientRect();
      return {
        left: (box.left - rect.left) / scale, right: (box.right - rect.left) / scale,
        top: (box.top - rect.top) / scale, bottom: (box.bottom - rect.top) / scale,
      };
    });
    const reserve = type === "FiLKSampler" ? 37 : 0;
    const height = slots ? Math.max(88, host.offsetHeight - (host.hasAttribute("data-fil-vault-extra") ? 88 : 0)) : 88;
    const fit = fitPortrait(host.offsetWidth, height - reserve, labels);
    // At very narrow widths reserve a separate row instead of covering a port.
    const extra = !!slots && !fit.size;
    host.toggleAttribute("data-fil-vault-extra", extra);
    const size = extra ? 88 : fit.size;
    art.style.width = size + "px";
    art.style.left = (extra ? (host.offsetWidth - size) / 2 : Math.round(fit.x)) - 7 + "px";
    art.style.top = (extra ? host.offsetHeight - reserve - size : fit.y) + "px";
    const title = frame.querySelector<HTMLElement>('[data-part="node-title"]');
    if (title) frame.toggleAttribute("data-fil-vault-long", title.offsetWidth + 155 > host.offsetWidth);
  }
  const resize = new ResizeObserver(layout);
  // KSampler sorts ports after the Vue frame mounts. That moves labels
  // without resizing them, so ResizeObserver alone misses the new order.
  const ports = new MutationObserver(records => {
    if (records.some(r => r.type !== "attributes" || (r.target as Element).classList.contains("lg-slot"))) {
      layout();
    }
  });
  if (slots) ports.observe(slots, {
    childList: true, subtree: true, characterData: true, attributeFilter: ["style"],
  });
  resize.observe(host);
  const title = frame.querySelector<HTMLElement>('[data-part="node-title"]');
  if (title) resize.observe(title);
  if (slots) for (const label of slots.querySelectorAll('[data-part="slot-label"]')) resize.observe(label);
  return { host, screen, type, dispose() {
    ports.disconnect();
    resize.disconnect();
    screen.remove();
    host.removeAttribute("data-fil-vault-extra");
    frame.removeAttribute("data-fil-vault-long");
  } };
}

const mounted = new Map<HTMLElement, ReturnType<typeof attach>>();

// Called by the existing panel runtime after graph edits and theme switches.
// Nodes 2.0 can replace the entire body on expand without replacing the frame.
export function syncVaultScreens(enabled: boolean) {
  for (const [frame, item] of mounted) {
    if (enabled && item.screen.isConnected && frame.dataset.nodeType === item.type &&
        frame.contains(item.host) && item.host.closest('[data-part="node-body"]') &&
        (item.type === "FiLChannel" || item.host.matches('[data-part="node-slots"]') || !item.host.querySelector('[data-part="node-slots"]'))) continue;
    item.dispose();
    mounted.delete(frame);
  }
  if (!enabled) return;
  for (const frame of document.querySelectorAll<HTMLElement>(".lg-node[data-fil-modern-frame]")) {
    const type = frame.dataset.nodeType;
    if (!type || !portraits.has(type) || mounted.has(frame)) continue;
    // A collapsed header has a separate, invisible socket overlay, but no body.
    const body = frame.querySelector<HTMLElement>('[data-part="node-body"]');
    if (!body) continue;
    // Channel docks sockets beside its controls and has no full-width slot row.
    const slots = type === "FiLChannel" ? null : body.querySelector<HTMLElement>('[data-part="node-slots"]');
    mounted.set(frame, attach(frame, slots ?? body, slots, type));
  }
}
