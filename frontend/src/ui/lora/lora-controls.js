import { DEFAULTS, makeSettingsForm } from "./settings.js";
import { usePanelText } from "@/composables/usePanelText";
import { watchEffect } from "vue";
import { catalogButton, loraFileLabel, loraPath, mountLoraCatalog } from "./lora-catalog.js";

const SETTINGS = "filLoraPreferences";
const STOCK_STEP = 0.05;

const STRENGTH_MIN = -10;
const STRENGTH_MAX = 10;

function readNumber(value, fallback, min, max) {
  return typeof value === "number" && Number.isFinite(value) && value >= min && value <= max ? value : fallback;
}

function preferences(node, state) {
  const saved = node.properties?.[SETTINGS];
  const model = readNumber(state.strength_model, 1, STRENGTH_MIN, STRENGTH_MAX);
  const clip = readNumber(state.strength_clip, 1, STRENGTH_MIN, STRENGTH_MAX);
  const min = readNumber(saved?.min, DEFAULTS.min, -10, 10);
  const max = readNumber(saved?.max, DEFAULTS.max, -10, 10);
  const valid = Object.fromEntries(Object.entries(DEFAULTS).filter(([,v])=>typeof v === "boolean")
    .map(([k,v])=>[k,typeof saved?.[k] === "boolean" ? saved[k] : v]));
  const option = (key, choices) => choices.includes(saved?.[key]) ? saved[key] : DEFAULTS[key];
  return {
    ...DEFAULTS, ...valid,
    min: min < max ? min : DEFAULTS.min, max: min < max ? max : DEFAULTS.max,
    view: option("view",["cards","compact","list"]),
    thumb: option("thumb",[48,64,80,96]),
    zoom: option("zoom",["off","click","hover"]),
    zoomSize: option("zoomSize",[256,384,512,768]),
    inactive: option("inactive",["collapse","hide","dim"]),
    limit: option("limit",[0,3,5,6,8,10]),
    fine: readNumber(saved?.fine, DEFAULTS.fine, 0.01, 2),
    strength: readNumber(saved?.strength, model, STRENGTH_MIN, STRENGTH_MAX),
    clip: readNumber(saved?.clip ?? saved?.strength, clip, STRENGTH_MIN, STRENGTH_MAX),
    step: readNumber(saved?.step, STOCK_STEP, 0.01, 2),
    names: ["path", "suffix"].includes(saved?.names) ? saved.names : "short",
  };
}

function stackNames(raw) {
  return new Set(raw.split("\n").map(line => {
    const text = line.trim().replace(/^#\s*/, "").replace(/^<lora:/, "");
    return loraPath(text.split(":")[0].replace(/>$/, ""));
  }).filter(Boolean));
}

function transact(node, action) {
  const graph = node.graph;
  graph?.beforeChange?.();
  try {
    action();
  } finally {
    graph?.afterChange?.();
    graph?.setDirtyCanvas?.(true, true);
  }
}

function updateLabels(host, mode) {
  for (const cell of host.querySelectorAll(".fil-cycler-select-wrap[title]")) {
    const trigger = cell.querySelector(".fil-combo-trigger");
    const label = cell.querySelector(".fil-combo-trigger-label");
    if (!trigger || !label) continue;
    if (mode === "short" || label.classList.contains("is-placeholder")) {
      trigger.removeAttribute("aria-label");
      delete label.dataset.filLoraName;
      delete label.dataset.filLoraTail;
      continue;
    }
    const name = mode === "path" ? loraPath(cell.title) : loraFileLabel(cell.title);
    label.dataset.filLoraName = mode === "suffix" && name.length > 18 ? name.slice(0, -13) : name;
    label.dataset.filLoraTail = mode === "suffix" && name.length > 18 ? name.slice(-13) : "";
    trigger.setAttribute("aria-label", name);
  }
}

export function attachLoraControls(node, controller, watchExit) {
  const host = controller.host;
  const state = controller.state.nodeState;
  const lifecycle = new AbortController();
  const { signal } = lifecycle;
  let draft;
  const ui = controller.state.ui ??= {};
  let closePopup;
  let clearMotion;
  const settings = () => preferences(node, state);
  const tr = usePanelText();
  const settingsButton = catalogButton("", "fil-lora-gear");
  const stop = watchEffect(() => {
    settingsButton.title = tr("LoRA settings", "Настройки LoRA");
    settingsButton.setAttribute("aria-label", settingsButton.title);
  });
  signal.addEventListener("abort", stop, { once: true });
  settingsButton.setAttribute("aria-haspopup", "dialog");
  settingsButton.setAttribute("aria-expanded", "false");
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(icon.namespaceURI, "path");
  path.setAttribute("d", "M9.8 3h4.4l.5 2.3 1.4.8 2.2-.7 2.2 3.8-1.7 1.6v1.7l1.7 1.6-2.2 3.8-2.2-.7-1.4.8-.5 2.3H9.8l-.5-2.3-1.4-.8-2.2.7-2.2-3.8 1.7-1.6v-1.7L3.5 9.2l2.2-3.8 2.2.7 1.4-.8z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0z");
  icon.append(path);
  settingsButton.append(icon);

  function synchronize() {
    const band = host.querySelector(".fil-refresh-loras-btn")?.parentElement;
    if (band && settingsButton.parentElement !== band) band.append(settingsButton);
    const add = host.querySelector(".fil-band-add");
    if (add) add.setAttribute("aria-haspopup", "dialog");
    const next = draft ?? settings();
    if (JSON.stringify(ui.loraPreferences) !== JSON.stringify(next)) ui.loraPreferences = next;
    updateLabels(host, next.names);
  }

  const observer = new MutationObserver(synchronize);
  observer.observe(host, { subtree: true, childList: true, attributes: true, attributeFilter: ["title"] });
  synchronize();


  function open(trigger, kind) {
    if (trigger.getAttribute("aria-expanded") === "true") {
      closePopup?.(true);
      return;
    }
    closePopup?.();
    clearMotion?.();
    const events = new AbortController();
    const popup = document.createElement("div");
    popup.className = `fil-lora-popover fil-lora-${kind}`;
    popup.setAttribute("role", "dialog");
    const stopTitle = watchEffect(() => popup.setAttribute("aria-label", kind === "catalog"
      ? tr("LoRA model catalog", "Каталог LoRA") : tr("LoRA settings", "Настройки LoRA")));
    events.signal.addEventListener("abort", stopTitle, { once: true });
    trigger.setAttribute("aria-expanded", "true");

    const rect = trigger.getBoundingClientRect();
    const width = Math.min(kind === "catalog" ? Math.max(rect.width, 410) : 410, innerWidth - 24);
    const below = innerHeight - rect.bottom;
    const above = below < 300 && rect.top > below;
    popup.dataset.filLoraPicker = above ? "above" : "below";
    const left = kind === "catalog" ? rect.left : rect.right - width;
    popup.style.left = `${Math.max(12, Math.min(left, innerWidth - width - 12))}px`;
    popup.style.width = `${width}px`;
    popup.style[above ? "bottom" : "top"] = `${(above ? innerHeight - rect.top : rect.bottom) + 5}px`;
    popup.style.maxHeight = `${Math.max(100, (above ? rect.top : below) - 16)}px`;

    if (kind === "settings") {
      const box = host.getBoundingClientRect();
      const right = box.right + 18, left = box.left - width - 18;
      popup.style.left = (right + width < innerWidth ? right : left > 12 ? left : Math.max(12,(innerWidth-width)/2)) + "px";
      popup.style.bottom = "auto";
      popup.style.top = Math.max(12, Math.min(rect.top, innerHeight - 605)) + "px";
      popup.style.maxHeight = (innerHeight - parseFloat(popup.style.top) - 12) + "px";
    }
    const close = (restoreFocus = false) => {
      events.abort();
      trigger.setAttribute("aria-expanded", "false");
      popup.remove();
      if (draft) { draft = undefined; synchronize(); }
      if (closePopup === close) closePopup = undefined;
      if (restoreFocus && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
    closePopup = close;

    let focus;
    if (kind === "catalog") {
      focus = mountLoraCatalog(popup, {
        signal: events.signal,
        existingPaths: () => stackNames(String(state.lora_list ?? "")),
        addModels(names) {
          const current = String(state.lora_list ?? "");
          const existing = stackNames(current);
          const fresh = names.filter(name => !existing.has(loraPath(name)));
          if (fresh.length) {
            const { strength, clip, split } = settings();
            const rows = fresh.map(name => `${name}:${strength}:${split ? clip : strength}`);
            const separator = current && !current.endsWith("\n") ? "\n" : "";
            const serialized = current + separator + rows.join("\n");
            transact(node, () => {
              node.properties ??= {};
              const count = current.split("\n").filter(l=>l.trim()).length;
              const saved = Array.isArray(node.properties.filLoraRows) ? node.properties.filLoraRows : [];
              node.properties.filLoraRows = [
                ...Array.from({length:count}, (_,i)=>saved[i] ?? null),
                ...fresh.map(name=>({name,split,locked:false,enabled:true,solo:false})),
              ];
              state.lora_list = serialized;
            });
          }
          close(true);
        },
      });
    } else {
      const controls = makeSettingsForm(settings(), events.signal, next => {
        transact(node, () => {
          node.properties ??= {};
          node.properties[SETTINGS] = next;
        });
        close(true);
        synchronize();
      }, next => { draft = next; synchronize(); }, () => close(true));
      popup.append(controls.form);
      focus = controls.focus;
    }

    document.body.append(popup);
    const stopMotion = watchExit(popup, () => {
      if (clearMotion === stopMotion) clearMotion = undefined;
    });
    clearMotion = stopMotion;
    focus.focus({ preventScroll: true });

    const popupEvents = { signal: events.signal };
    document.addEventListener("pointerdown", event => {
      if (!popup.contains(event.target) && !trigger.contains(event.target)) close();
    }, { ...popupEvents, capture: true });
    popup.addEventListener("keydown", event => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close(true);
      }
    }, popupEvents);
    document.addEventListener("focusin", event => {
      if (!popup.contains(event.target) && !trigger.contains(event.target)) close();
    }, popupEvents);
    window.addEventListener("resize", () => close(), popupEvents);
    window.addEventListener("wheel", event => {
      if (!popup.contains(event.target)) close();
    }, { ...popupEvents, capture: true, passive: true });
  }

  const intercept = (target, kind, event) => {
    event.preventDefault();
    event.stopPropagation();
    open(target, kind);
  };
  host.addEventListener("click", event => {
    const add = event.target.closest(".fil-band-add");
    if (add && !add.disabled) intercept(add, "catalog", event);
    else if (settingsButton.contains(event.target)) intercept(settingsButton, "settings", event);
  }, { capture: true, signal });

  return {
    synchronize,
    dispose() {
      lifecycle.abort();
      observer.disconnect();
      closePopup?.();
      clearMotion?.();
      settingsButton.remove();
    },
  };
}
