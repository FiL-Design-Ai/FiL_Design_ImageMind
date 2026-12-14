// Icons for preview controls. CSS markers leave values, labels and events intact.
const paths = {
  auto: "M10 3l2.4 6.6L19 12l-6.6 2.4L10 21l-2.4-6.6L1 12l6.6-2.4L10 3ZM19 2v6m-3-3h6",
  gray: "M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20ZM12 2v20M8 4v16M5 6v12",
  patch: "M4 4h16v16H4zM8 8h8v8H8z",
  channels: "M5 20V9m7 11V4m7 16v-7M2 9h6m1-5h6m1 9h6",
  lab: "M12 2a6 6 0 1 0 0 12 6 6 0 1 0 0-12ZM8 10a6 6 0 1 0 0 12 6 6 0 1 0 0-12ZM16 10a6 6 0 1 0 0 12 6 6 0 1 0 0-12Z",
  identity: "M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M12 6a3 3 0 1 0 0 6 3 3 0 1 0 0-6ZM6 18a6 5 0 0 1 12 0",
  offset: "M3 3h12v5H8v7H3zM11 11h10v10H11z",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  file: "M5 2h9l5 5v15H5zM14 2v6h6M8 13h8m-8 4h8",
  folder: "M3 5h7l2 3h9v12H3zM3 11h18",
  model: "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10",
  lora: "M5 3c0 11 14 7 14 18M19 3c0 11-14 7-14 18M6 6h12M6 18h12",
  sampler: "M3 17h3l4-9 4 6 3-4h4",
  scheduler: "M3 20h18M3 20V4m3 13 5-7 4 3 5-8",
  size: "M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6",
  image: "M3 4h18v16H3zM3 17l6-6 4 4 3-3 5 5M16 8h.1",
  language: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM2 12h20M12 2c-5 5-5 15 0 20 5-5 5-15 0-20Z",
  text: "M4 5h16M4 10h16M4 15h12M4 20h8",
  tags: "M4 4h7l9 9-7 7-9-9zM8 8h.1",
  json: "M9 3H7v6l-3 3 3 3v6h2m6-18h2v6l3 3-3 3v6h-2",
  style: "M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z",
  sort: "M4 6h16M7 12h10M10 18h4",
  profile: "M4 5h16M4 12h16M4 19h16M8 2v6m8 1v6m-6 1v6",
  camera: "M3 7h5l2-3h4l2 3h5v13H3zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z",
  video: "M3 6h13v12H3zm13 4 5-3v10l-5-3",
  eye: "M2 12q10-14 20 0Q12 26 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
  plug: "M9 3v6m6-6v6M7 9h10v4a5 5 0 0 1-5 5v4m0-4a5 5 0 0 1-5-5z",
  shuffle: "M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3q3 0 4-3m4-6q1-3 4-3h3m-3-3 3 3-3 3",
  lock: "M6 10h12v10H6zm2 0V7a4 4 0 0 1 8 0v3",
  up: "M12 19V5m-6 6 6-6 6 6",
  down: "M12 5v14m-6-6 6 6 6-6",
  history: "M3 11a9 9 0 1 1 3 7M3 5v6h6m3-4v5l3 2",
  loop: "M3 11V7h16l-3-3m3 3-3 3M21 13v4H5l3 3m-3-3 3-3",
  stop: "M5 5h14v14H5z",
  directions: "M3 8h18m-4-4 4 4-4 4M21 16H3m4-4-4 4 4 4",
};

const fieldIcons = {
  correction: new Map([["Full Auto", "auto"], ["Gray World", "gray"], ["White Patch", "patch"],
    ["Channel Stretch", "channels"], ["LAB Enhance", "lab"]]),
  latents: new Map([["index_timestep_zero", "history"], ["index", "layers"], ["offset", "offset"], ["uxo", "directions"]]),
  preset: new Map([["none", "text"], ["use reference", "image"], ["krea2_identity", "identity"]]),
};

const byField = [
  [/after generate|после генерации|seed mode/u, "shuffle"],
  [/overlap|перекрыт|швы|seam fix/u, "layers"],
  [/color match|цвет|blend curve|look|палитр/u, "style"],
  [/traversal|порядок обхода/u, "directions"],
  [/snap grid|rounding|округлен|сетка/u, "size"],
  [/settings|настройки|method|метод|режим|^mode$|preset|пресет/u, "profile"],
  [/^(stage\s?[12] )?sampler(?: name)?$|^сэмплер/u, "sampler"],
  [/^(stage\s?[12] )?scheduler$|^планировщик/u, "scheduler"],
  [/\blora\b|лора/u, "lora"],
  [/model|checkpoint|модел|чекпоинт/u, "model"],
  [/language|язык/u, "language"],
  [/resolution|ratio|разрешение|пропорц/u, "size"],
  [/camera|lens|focal|камера|объектив|диафрагм/u, "camera"],
  [/upscal|resize|interpol|масштаб|интерполяц/u, "size"],
  [/format|формат/u, "file"],
  [/style|стиль/u, "style"],
  [/profile|quality|профил|качество/u, "profile"],
  [/sort|сортиров/u, "sort"],
  [/preview|превью|предпросмотр/u, "eye"],
  [/provider|провайдер/u, "plug"],
  [/response|output|result|ответ|вывод/u, "file"],
  [/update policy|sync|синхрон/u, "history"],
];
const byValue = new Map([
  ["text", "text"], ["текст", "text"], ["tags", "tags"], ["теги", "tags"],
  ["json", "json"], ["png", "image"], ["jpg", "image"], ["jpeg", "image"],
  ["webp", "image"], ["jxl", "image"], ["video", "video"], ["image", "image"],
  ["fixed", "lock"], ["fixed value", "lock"], ["random", "shuffle"], ["randomize", "shuffle"],
  ["increment", "up"], ["decrement", "down"], ["use last", "history"], ["new fixed", "lock"],
  ["sequential (loop)", "loop"], ["sequential (stop)", "stop"], ["ping-pong", "directions"],
  ["fixed index", "lock"], ["name (a-z)", "down"], ["name (z-a)", "up"],
  ["size (max to min)", "size"], ["active first", "sort"],
]);
const popupSelector = ".fil-ui-preview-picker, .fil-combo-panel, [data-fil-lora-picker].fil-lora-catalog";
const selectSelector = "select.fil-w-select-input, select.fil-motion-picker, select.pmp-sort-select";
const triggerSelector = `${selectSelector}, .fil-combo-trigger, .fil-band-add[aria-haspopup="dialog"]`;
let styleElement;

function installStyle() {
  if (styleElement?.isConnected) return;
  const maskRules = Object.entries(paths).map(([name, path]) => {
    const shape = encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${path}"/></svg>`);
    return `[data-fil-list-icon="${name}"] { --fil-list-mask: url("data:image/svg+xml,${shape}"); }`;
  }).join("\n");
  styleElement = document.createElement("style");
  styleElement.textContent = `${maskRules}
    [data-fil-list-icon]::before, .fil-list-option-icon {
      content: ""; display: inline-block; flex: 0 0 13px;
      width: 13px; height: 13px; margin-inline-end: 6px; vertical-align: -.16em;
      mask: var(--fil-list-mask) center / contain no-repeat;
      background: var(--fil-ui-accent); pointer-events: none;
    }
    .fil-list-option-icon::before { content: none; }
    .fil-combo-folder-icon[data-fil-list-icon="folder"] { font-size: 0; }
    .fil-combo-folder-icon[data-fil-list-icon="folder"]::before { margin: 0; vertical-align: middle; }
    [data-fil-stage-panel] .stage label > span:first-child[data-fil-list-icon] {
      width: 78px; white-space: nowrap;
    }
    [data-fil-stage-panel] .stage label > span[data-fil-list-icon] + select { min-width: 0; }
    [data-fil-ui-preview-host] .fil-krea2-root .fil-w-label[data-krea-label][data-fil-list-icon]::before {
      content: ""; vertical-align: middle;
    }
    [data-fil-ui-preview-host] .fil-krea2-root .fil-w-label[data-krea-label][data-fil-list-icon]::after {
      content: attr(data-krea-label); font: 12px/18px "Segoe UI",sans-serif; vertical-align: middle;
    }
    .fil-lora-folder-label[data-fil-list-icon], .fil-lora-file-label[data-fil-list-icon] { white-space: nowrap; }
    .fil-ksampler-commit-picker option:checked .fil-list-option-icon {
      background: currentColor;
    }
    .fil-ksampler-commit-picker selectedcontent .fil-list-option-icon { display: none; }
    .fil-ui-preview-options [data-fil-list-icon] { display: flex; align-items: center; }
  `;
  document.head.append(styleElement);
}

function clean(value) {
  return value.trim().toLowerCase().replaceAll("_", " ");
}

function classify(control) {
  if (control.closest(".fil-color-wizard-root")) return "correction";
  if (control.closest(".fil-ee-field")) return control.closest(".fil-ee-system-box") ? "preset" : "latents";
  if (control.closest(".fil-ee-role")) return "image";
  if (control.closest(".fil-ee-window")) return "history";
  if (control.closest(".fil-sort-select-wrap")) return "sort";
  if (control.closest(".fil-cycler-mode-select")) return "loop";
  const row = control.closest(".fil-ksampler-prototype-widget");
  const label = control.closest(".fil-w-select, .fil-combo")
    ?.querySelector(".fil-w-select-label, .fil-w-select-inline-label, .fil-combo-label");
  const field = clean(control.dataset.field || row?.dataset.parameter
    || control.getAttribute("aria-label") || label?.textContent ||
    control.closest(".fil-krea2-field,.fil-ee-field")?.querySelector("label")?.textContent || "")
    .replace(/^[^\p{L}\p{N}]+/u, "");
  if (control.closest("[data-fil-lora-prototype]") && control.matches(".fil-combo-trigger")) return "lora";
  return byField.find(([test]) => test.test(field))?.[1];
}

function optionIcon(value, fallback) {
  const text = clean(value);
  return byValue.get(text) || fallback || (/\.safetensors$|\.ckpt$|\.gguf$/.test(text) ? "model" : "");
}

export function attachListIcons(host, signal) {
  if (signal.aborted) return;
  installStyle();
  const marked = new Set();
  const optionSpans = new Set();
  let pending;
  let popupObserver;

  function mark(element, name) {
    if (!name || !element || element.querySelector("svg, .fil-combo-folder-icon")) return;
    if (element.dataset.filListIcon === name) return;
    element.dataset.filListIcon = name;
    marked.add(element);
  }

  function decoratePopup(panel, fallback, select) {
    for (const row of panel.querySelectorAll(".fil-lora-folder-label, .fil-lora-file-label")) {
      const isModel = panel.hasAttribute("data-fil-ui-cycler-catalog");
      mark(row, row.matches(".fil-lora-folder-label") ? "folder" : isModel ? "model" : "lora");
    }
    const options = select?.matches("select") ? new Map([...select.options].map(option => [option.text, option.value])) : null;
    for (const row of panel.querySelectorAll("button[role=option]")) {
      const folder = row.querySelector(".fil-combo-folder-icon");
      if (folder && select?.closest(".fil-cycler-select-wrap")) {
        mark(folder, "folder");
        continue;
      }
      const value = options?.get(row.textContent) || row.title || row.textContent;
      if (fieldIcons[fallback]) {
        const icon = fieldIcons[fallback].get(value);
        if (icon === "identity" && row.textContent.startsWith("🎯")) row.textContent = row.textContent.slice(2).trimStart();
        if (icon) mark(row, icon);
        continue;
      }
      mark(row, optionIcon(value, fallback));
    }
  }

  function decorateHost() {
    for (const control of host.querySelectorAll(selectSelector)) {
      const kind = classify(control);
      const label = control.closest(".fil-w-select, .fil-ksampler-prototype-widget")
        ?.querySelector(".fil-w-select-label, .fil-w-select-inline-label, :scope > span:first-child")
        || control.closest(".fil-ee-field")?.querySelector(".fil-ee-field-label")
        || control.closest(".fil-krea2-field")?.querySelector("label.fil-w-label")
        || (control.matches("[data-field]") ? control.previousElementSibling : null);
      if (!control.matches(".fil-ksampler-commit-picker") &&
          (label?.closest(".fil-krea2-field") || !/^\p{Extended_Pictographic}/u.test(label?.textContent?.trim() || ""))) mark(label, kind === "latents" ? "layers" : kind === "preset" ? "profile" : kind);
      // These controls opt into the customizable select picker. Their option
      // values stay plain text in both the native and enhanced presentations.
      if (kind && control.matches(".fil-ksampler-commit-picker") && window.HTMLSelectedContentElement) {
        mark(control.querySelector("selectedcontent"), kind);
        for (const option of control.options) {
          if (option.querySelector(".fil-list-option-icon")) continue;
          const icon = document.createElement("span");
          icon.className = "fil-list-option-icon";
          icon.setAttribute("aria-hidden", "true");
          icon.dataset.filListIcon = optionIcon(option.value, kind);
          option.prepend(icon);
          optionSpans.add(icon);
        }
      }
    }
    for (const trigger of host.querySelectorAll(".fil-combo-trigger")) {
      const kind = classify(trigger);
      const selected = trigger.querySelector(".fil-combo-trigger-label")?.textContent.trim();
      mark(trigger, kind === "correction" ? fieldIcons.correction.get(selected) || "lab" : kind);
    }
    for (const option of host.querySelectorAll(".fil-review-seed-menu button, .fil-ksampler-classic-seed-menu button")) {
      mark(option, optionIcon(option.textContent));
    }
    if (host.matches(popupSelector)) decoratePopup(host);
    for (const element of marked) if (!element.isConnected) marked.delete(element);
  }

  function onOpen(event) {
    if (event.type === "mousedown" && event.button !== 0) return;
    if (event.type === "keydown" && !["Enter", " ", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    const control = event.target.closest?.(triggerSelector);
    if (!control || !host.contains(control)) return;
    if (event.type === "click" && control.matches(selectSelector)) return;
    if (event.type === "mousedown" && !control.matches(selectSelector)) return;
    const existing = new Set(document.querySelectorAll(popupSelector));
    cancelAnimationFrame(pending);
    pending = requestAnimationFrame(() => {
      const activePopup = [...document.querySelectorAll(popupSelector)].find(panel => !existing.has(panel));
      if (!activePopup) return;
      const kind = classify(control);
      popupObserver?.disconnect();
      popupObserver = new MutationObserver(() => decoratePopup(activePopup, kind, control));
      popupObserver.observe(activePopup, { subtree: true, childList: true });
      decoratePopup(activePopup, kind, control);
    });
  }

  decorateHost();
  const observer = new MutationObserver(decorateHost);
  observer.observe(host, { subtree: true, childList: true });
  for (const type of ["mousedown", "click", "keydown"]) document.addEventListener(type, onOpen, { capture: true, signal });
  signal.addEventListener("abort", () => {
    observer.disconnect();
    popupObserver?.disconnect();
    cancelAnimationFrame(pending);
    for (const element of marked) delete element.dataset.filListIcon;
    for (const element of optionSpans) element.remove();
  }, { once: true });
}
