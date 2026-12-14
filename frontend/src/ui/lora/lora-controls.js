import { usePanelText } from "@/composables/usePanelText";
import { watchEffect } from "vue";
import { catalogButton, loraFileLabel, loraPath, mountLoraCatalog } from "./lora-catalog.js";

const SETTINGS = "filLoraPreferences";
const STOCK_STEP = 0.05;
const WEIGHTS = ".fil-weight-cell";
const STRENGTH_MIN = -10;
const STRENGTH_MAX = 10;

function readNumber(value, fallback, min, max) {
  return typeof value === "number" && Number.isFinite(value) && value >= min && value <= max ? value : fallback;
}

function preferences(node, state) {
  const saved = node.properties?.[SETTINGS];
  const model = readNumber(state.strength_model, 1, STRENGTH_MIN, STRENGTH_MAX);
  const clip = readNumber(state.strength_clip, 1, STRENGTH_MIN, STRENGTH_MAX);
  return {
    strength: readNumber(saved?.strength, model, STRENGTH_MIN, STRENGTH_MAX),
    clip: readNumber(saved?.strength, clip, STRENGTH_MIN, STRENGTH_MAX),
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

function weightValue(input) {
  return input.value.trim() ? Number(input.value) : NaN;
}

function styleWeights(host, signal) {
  let frame = 0;
  const schedule = () => {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      for (const cell of host.querySelectorAll(WEIGHTS)) {
        const input = cell.querySelector(".fil-w-num");
        if (!input) continue;
        const value = weightValue(input);
        // Give common strengths (0–1) half the track without clipping higher values.
        const magnitude = Math.abs(value);
        const width = !Number.isFinite(value) ? 0 : magnitude <= 1
          ? magnitude / 2 : Math.min(1, .5 + (magnitude - 1) / (2 * (STRENGTH_MAX - 1)));
        cell.style.setProperty("--fil-lora-weight", String(width));
        cell.toggleAttribute("data-negative-weight", value < 0);
      }
    });
  };
  for (const type of ["click", "input", "focusout", "keydown", "pointermove"]) {
    host.addEventListener(type, event => {
      if (event.type === "pointermove" && !event.buttons) return;
      if (event.target.closest?.(WEIGHTS)) schedule();
    }, { capture: true, signal });
  }
  signal.addEventListener("abort", () => cancelAnimationFrame(frame), { once: true });
  return schedule;
}

function commitWeight(input, value) {
  const bounded = Math.max(STRENGTH_MIN, Math.min(STRENGTH_MAX, value));
  const next = String(Math.round(bounded * 100) / 100);
  if (input.value === next) return;
  input.value = next;
  // Use the panel's own text commit so MODEL/CLIP linkage and serialization stay intact.
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new FocusEvent("blur"));
  if (document.activeElement === input) input.dispatchEvent(new FocusEvent("focus"));
}

function attachWeightStep(host, getStep, signal) {
  const options = { capture: true, signal };
  host.addEventListener("click", event => {
    const step = getStep();
    const arrow = event.target.closest(`${WEIGHTS} .fil-w-num-arrow`);
    if (!arrow || step === STOCK_STEP) return;
    const input = arrow.closest(".fil-w-num-wrap")?.querySelector(".fil-w-num");
    if (!input || input.disabled || !Number.isFinite(weightValue(input))) return;
    event.stopPropagation();
    const direction = arrow.classList.contains("fil-w-num-arrow-left") ? -1 : 1;
    commitWeight(input, weightValue(input) + direction * step * (event.shiftKey ? 10 : 1));
  }, options);

  host.addEventListener("keydown", event => {
    const input = event.target;
    const step = getStep();
    if (step === STOCK_STEP || !input.matches(`${WEIGHTS} .fil-w-num`)
      || !["ArrowUp", "ArrowDown"].includes(event.key) || !Number.isFinite(weightValue(input))) return;
    event.preventDefault();
    event.stopPropagation();
    const direction = event.key === "ArrowUp" ? 1 : -1;
    commitWeight(input, weightValue(input) + direction * step * (event.shiftKey ? 10 : 1));
  }, options);

  host.addEventListener("pointerdown", event => {
    const step = getStep();
    const handle = event.target.closest(`${WEIGHTS} .fil-w-num-scrub:not(.is-editing)`);
    if (!handle || step === STOCK_STEP || event.button !== 0 || !event.isPrimary) return;
    const input = handle.parentElement.querySelector(".fil-w-num");
    const initial = input ? weightValue(input) : NaN;
    if (!input || input.disabled || !Number.isFinite(initial)) return;
    event.preventDefault();
    event.stopPropagation();
    const startX = event.clientX;
    const id = event.pointerId;
    const drag = new AbortController();
    const dragOptions = { signal: drag.signal };
    const stop = () => drag.abort();
    signal.addEventListener("abort", stop, { once: true });
    drag.signal.addEventListener("abort", () => signal.removeEventListener("abort", stop), { once: true });
    let moved = false;
    handle.setPointerCapture(id);
    handle.addEventListener("pointermove", move => {
      if (move.pointerId !== id) return;
      const pixels = move.clientX - startX;
      if (!moved && Math.abs(pixels) < 3) return;
      moved = true;
      commitWeight(input, initial + Math.trunc(pixels / 10) * step);
    }, dragOptions);
    handle.addEventListener("pointerup", end => {
      if (end.pointerId !== id) return;
      stop();
      if (!moved) { input.focus(); input.select(); }
    }, dragOptions);
    handle.addEventListener("lostpointercapture", stop, dragOptions);
  }, options);
}

function makeSettingsForm(value, signal, save) {
  const tr = usePanelText();
  const form = document.createElement("form");
  form.className = "fil-lora-settings-form";
  const title = document.createElement("strong");
  const labels = new Map([[title, ["LoRA settings", "Настройки LoRA"]]]);
  form.append(title);

  const addField = (labelText, field) => {
    const label = document.createElement("label");
    const text = document.createElement("span");
    labels.set(text, labelText);
    label.append(text, field);
    form.append(label);
  };
  const numeric = (name, value, min, max) => {
    const field = document.createElement("input");
    field.type = "number";
    field.required = true;
    field.min = min;
    field.max = max;
    field.step = "0.01";
    field.value = value;
    addField(name, field);
    return field;
  };
  const strength = numeric(["Default strength", "Вес по умолчанию"], Math.round(value.strength * 100) / 100, -10, 10);
  const step = numeric(["Strength step", "Шаг веса"], value.step, 0.01, 2);
  const names = document.createElement("select");
  for (const [id, label] of [["short", ["File name", "Имя файла"]], ["path", ["Full path", "Полный путь"]], ["suffix", ["Keep ending", "Конец имени"]]]) {
    const option = new Option("", id);
    names.add(option);
    labels.set(option, label);
  }
  names.value = value.names;
  addField(["Model names", "Названия моделей"], names);
  const apply = catalogButton("", "fil-lora-confirm");
  labels.set(apply, ["Apply", "Применить"]);
  const stop = watchEffect(() => {
    for (const [element, pair] of labels) element.textContent = tr(...pair);
  });
  signal.addEventListener("abort", stop, { once: true });
  apply.type = "submit";
  form.append(apply);
  form.addEventListener("submit", event => {
    event.preventDefault();
    save({ strength: strength.valueAsNumber, step: step.valueAsNumber, names: names.value });
  });
  return { form, focus: strength };
}

export function attachLoraControls(node, controller, watchExit) {
  const host = controller.host;
  const state = controller.state.nodeState;
  const lifecycle = new AbortController();
  const { signal } = lifecycle;
  const updateWeightStyle = styleWeights(host, signal);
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
    updateLabels(host, settings().names);
    updateWeightStyle();
  }

  const observer = new MutationObserver(synchronize);
  observer.observe(host, { subtree: true, childList: true, attributes: true, attributeFilter: ["title"] });
  synchronize();
  attachWeightStep(host, () => settings().step, signal);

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
    const width = Math.min(kind === "catalog" ? Math.max(rect.width, 410) : 292, innerWidth - 24);
    const below = innerHeight - rect.bottom;
    const above = below < 300 && rect.top > below;
    popup.dataset.filLoraPicker = above ? "above" : "below";
    const left = kind === "catalog" ? rect.left : rect.right - width;
    popup.style.left = `${Math.max(12, Math.min(left, innerWidth - width - 12))}px`;
    popup.style.width = `${width}px`;
    popup.style[above ? "bottom" : "top"] = `${(above ? innerHeight - rect.top : rect.bottom) + 5}px`;
    popup.style.maxHeight = `${Math.max(100, (above ? rect.top : below) - 16)}px`;

    const close = (restoreFocus = false) => {
      events.abort();
      trigger.setAttribute("aria-expanded", "false");
      popup.remove();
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
            const { strength, clip } = settings();
            const rows = fresh.map(name => `${name}:${strength}:${clip}`);
            const separator = current && !current.endsWith("\n") ? "\n" : "";
            const serialized = current + separator + rows.join("\n");
            transact(node, () => { state.lora_list = serialized; });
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
        synchronize();
        close(true);
      });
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
    if (add) intercept(add, "catalog", event);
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
