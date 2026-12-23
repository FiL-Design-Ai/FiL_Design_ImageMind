import { usePanelText } from "@/composables/usePanelText";
import { watchEffect } from "vue";
import "./settings.css";

export const DEFAULTS = Object.freeze({
  view: "compact", thumb: 64, zoom: "click", zoomSize: 512, names: "short",
  inactive: "collapse", numbers: false, limit: 0, split: true, strength: 1,
  clip: 1, min: -1, max: 2, step: 0.05, fine: 0.01, exact: true,
  reset: true, wheel: true,
});

const sizes = (...values) => values.map(size => [size, [`${size} px`, `${size} px`]]);
let settingsId = 0;

export function makeSettingsForm(value, signal, save, preview, cancel) {
  const tr = usePanelText();
  const id = `fil-lora-prefs-${++settingsId}`;
  const labels = new Map();
  const fields = new Map();
  const tabs = [];
  const events = { signal };

  function element(tag, className, label) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (label) labels.set(node, label);
    return node;
  }

  const form = element("form", "fil-lora-prefs");
  form.noValidate = true;
  const title = element("h2", "fil-lora-prefs-title", ["LoRA settings", "Настройки LoRA"]);
  const tablist = element("div", "fil-lora-prefs-tabs");
  tablist.setAttribute("role", "tablist");
  const body = element("div", "fil-lora-prefs-body");
  const footer = element("div", "fil-lora-prefs-footer");
  form.append(title, tablist, body, footer);

  function button(className, label, action) {
    const control = element("button", className, label);
    control.type = action ? "button" : "submit";
    if (action) control.addEventListener("click", action, events);
    return control;
  }

  function selectTab(index, moveFocus = false) {
    tabs.forEach(({ control, panel }, current) => {
      const active = index === current;
      control.tabIndex = active ? 0 : -1;
      control.setAttribute("aria-selected", String(active));
      panel.hidden = !active;
    });
    if (moveFocus) tabs[index].control.focus();
    body.scrollTop = 0;
  }

  function tab(label) {
    const index = tabs.length;
    const control = button("fil-lora-prefs-tab", label, () => selectTab(index));
    const panel = element("div", "fil-lora-prefs-panel");
    control.id = `${id}-tab-${index}`;
    panel.id = `${id}-panel-${index}`;
    control.setAttribute("role", "tab");
    control.setAttribute("aria-controls", panel.id);
    panel.setAttribute("role", "tabpanel");
    panel.setAttribute("aria-labelledby", control.id);
    tabs.push({ control, panel });
    tablist.append(control);
    body.append(panel);
    return panel;
  }

  tablist.addEventListener("keydown", event => {
    const current = tabs.findIndex(({ control }) => control === event.target);
    if (current < 0) return;
    const indexes = {
      ArrowLeft: (current + tabs.length - 1) % tabs.length,
      ArrowRight: (current + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    if (!Object.hasOwn(indexes, event.key)) return;
    event.preventDefault();
    selectTab(indexes[event.key], true);
  }, events);

  function field(panel, key, label, input, read, write) {
    const row = element("label", "fil-lora-prefs-row");
    const caption = element("span", "", label);
    input.name = key;
    row.append(caption, input);
    panel.append(row);
    fields.set(key, { input, panel, read, write });
    write(value?.[key] ?? DEFAULTS[key]);
  }

  function choice(panel, key, label, options) {
    const input = element("select");
    for (const [optionValue, optionLabel] of options) {
      const option = element("option", "", optionLabel);
      option.value = optionValue;
      input.append(option);
    }
    field(panel, key, label, input,
      () => typeof DEFAULTS[key] === "number" ? Number(input.value) : input.value,
      next => { input.value = options.some(([option]) => option === next) ? next : DEFAULTS[key]; });
  }

  function number(panel, key, label, min = -10, max = 10) {
    const input = element("input");
    input.type = "number";
    input.required = true;
    input.min = min;
    input.max = max;
    input.step = "any";
    field(panel, key, label, input,
      () => input.valueAsNumber, next => { input.value = next; });
  }

  function toggle(panel, key, label) {
    const input = element("input", "fil-lora-prefs-switch");
    input.type = "checkbox";
    input.setAttribute("role", "switch");
    field(panel, key, label, input,
      () => input.checked, next => { input.checked = next; });
  }

  const layout = tab(["Layout", "Вид"]);
  choice(layout, "view", ["Stack view", "Вид списка"], [
    ["cards", ["Cards", "Карточки"]],
    ["compact", ["Compact", "Компактно"]],
    ["list", ["List", "Список"]],
  ]);
  choice(layout, "names", ["Model names", "Названия моделей"], [
    ["short", ["File name", "Имя файла"]],
    ["path", ["Full path", "Полный путь"]],
    ["suffix", ["Keep ending", "Показывать конец"]],
  ]);
  choice(layout, "inactive", ["Inactive LoRAs", "Неактивные LoRA"], [
    ["collapse", ["Collapse", "Свернуть"]],
    ["dim", ["Dim", "Приглушить"]],
    ["hide", ["Hide", "Скрыть"]],
  ]);
  choice(layout, "limit", ["Visible rows", "Видимых строк"], [
    [0, ["All", "Все"]], ...[3, 5, 6, 8, 10].map(count => [count, [String(count), String(count)]]),
  ]);
  toggle(layout, "numbers", ["Number rows", "Нумеровать строки"]);

  const previews = tab(["Previews", "Превью"]);
  choice(previews, "thumb", ["Thumbnail size", "Размер миниатюры"], sizes(48, 64, 80, 96));
  choice(previews, "zoom", ["Enlarge previews", "Увеличение превью"], [
    ["hover", ["On hover", "При наведении"]],
    ["click", ["On click", "По клику"]],
    ["off", ["Off", "Выключено"]],
  ]);
  choice(previews, "zoomSize", ["Enlarged size", "Размер при увеличении"], sizes(256, 384, 512, 768));

  const weights = tab(["Weights", "Веса"]);
  toggle(weights, "split", ["Separate MODEL / CLIP for new LoRAs", "Раздельно MODEL / CLIP для новых LoRA"]);
  number(weights, "strength", ["Initial MODEL", "Начальный MODEL"]);
  number(weights, "clip", ["Initial CLIP", "Начальный CLIP"]);
  number(weights, "min", ["Scale minimum", "Минимум шкалы"]);
  number(weights, "max", ["Scale maximum", "Максимум шкалы"]);
  number(weights, "step", ["Step", "Шаг"], 0.01, 2);
  number(weights, "fine", ["Shift step", "Шаг с Shift"], 0.01, 2);
  toggle(weights, "exact", ["Exact value field", "Поле точного значения"]);
  toggle(weights, "reset", ["Reset on double-click", "Сброс двойным кликом"]);
  toggle(weights, "wheel", ["Adjust with Ctrl + scroll", "Менять через Ctrl + колесо"]);

  const min = fields.get("min").input;
  const max = fields.get("max").input;
  const rangeError = element("p", "fil-lora-prefs-error", [
    "The maximum must be greater than the minimum.",
    "Максимум должен быть больше минимума.",
  ]);
  rangeError.id = `${id}-range-error`;
  rangeError.hidden = true;
  rangeError.setAttribute("role", "status");
  max.setAttribute("aria-describedby", rangeError.id);
  max.closest("label").after(rangeError);

  function updateRange() {
    const clip = fields.get("clip").input;
    clip.disabled = !fields.get("split").input.checked;
    if (clip.disabled && !Number.isFinite(clip.valueAsNumber)) clip.value = DEFAULTS.clip;
    const invalid = min.valueAsNumber >= max.valueAsNumber;
    rangeError.hidden = !invalid;
    max.setCustomValidity(invalid ? rangeError.textContent : "");
  }

  function readSettings() {
    return Object.fromEntries([...fields].map(([key, { read }]) => [key, read()]));
  }

  function updatePreview() {
    updateRange();
    if (form.checkValidity()) preview?.(readSettings());
  }

  const reset = button("fil-lora-prefs-reset", ["Reset defaults", "По умолчанию"], () => {
    for (const [key, { write }] of fields) write(DEFAULTS[key]);
    updatePreview();
  });
  const dismiss = button("fil-lora-prefs-cancel", ["Cancel", "Отмена"], () => cancel?.());
  const apply = button("fil-lora-prefs-apply", ["Apply", "Применить"]);
  footer.append(reset, dismiss, apply);
  form.addEventListener("input", updatePreview, events);
  form.addEventListener("submit", event => {
    event.preventDefault();
    updateRange();
    for (const { input, panel } of fields.values()) {
      if (input.validity.valid) continue;
      selectTab(tabs.findIndex(tab => tab.panel === panel));
      input.reportValidity();
      return;
    }
    save(readSettings());
  }, events);

  const stop = watchEffect(() => {
    for (const [node, pair] of labels) node.textContent = tr(...pair);
    tablist.setAttribute("aria-label", title.textContent);
    updateRange();
  });
  signal.addEventListener("abort", stop, { once: true });
  selectTab(0);
  return { form, focus: tabs[0].control };
}
