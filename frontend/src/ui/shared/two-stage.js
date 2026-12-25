import { randomSeed } from "@/nodes2/util";
import { watch } from "vue";
import { useI18n } from "@/composables/useI18n";
import { bindNumericEscape } from "@/composables/useNumericEscape";
import { inputConnected, inputLinkId } from "@/nodes2/graphAccess";
import { attachPreviewControls } from "./preview-controls.js";

const icon = path => `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
  stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
const seedIcons = {
  randomize: "M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3q3 0 4-3m4-6q1-3 4-3h3m-3-3 3 3-3 3",
  fixed: "M7 3h10l-2 7 4 5H5l4-5Zm5 12v6",
  increment: "M12 19V5m-6 6 6-6 6 6",
  decrement: "M12 5v14m-6-6 6 6 6-6",
};
const profiles = {
  fast: ["Fast", 12, 8, 1],
  balanced: ["Balanced", 16, 8, 1.5],
  maximum_detail: ["Maximum detail", 20, 12, 2],
};
const russian = new Map(Object.entries({
  Seed: "Сид",
  "New fixed random seed": "Новый случайный фиксированный сид",
  "Decrease seed": "Уменьшить сид",
  "Increase seed": "Увеличить сид",
  randomize: "Случайный",
  fixed: "Фиксированный",
  increment: "Увеличивать",
  decrement: "Уменьшать",
  Manual: "Вручную",
  Auto: "Авто",
  Handoff: "Переход",
  "Handoff percent": "Процент перехода",
  Profile: "Профиль",
  "Quality profile": "Профиль качества",
  Fast: "Быстрый",
  Balanced: "Сбалансированный",
  "Maximum detail": "Максимум деталей",
  Steps: "Шаги",
  Sampler: "Сэмплер",
  Scheduler: "Планировщик",
  "RAW sampler": "Сэмплер RAW",
  "RAW scheduler": "Планировщик RAW",
  "Turbo sampler": "Сэмплер Turbo",
  "Turbo scheduler": "Планировщик Turbo",
  Advanced: "Дополнительно",
  Width: "Ширина",
  Height: "Высота",
  "Swap width and height": "Поменять ширину и высоту",
  "Reset size": "Сбросить размер",
  "Reset width and height to Auto": "Вернуть ширину и высоту в режим «Авто»",
  "Latent resize": "Размер латента",
  "Zero negative": "Обнулить негатив",
  "Live preview": "Предпросмотр",
  "Connected input": "Подключённый вход",
  Connected: "Подключён",
  Linked: "Связан",
  "Driven by input": "Задаётся входом",
  "Turbo only": "Только Turbo",
  "RAW only": "Только RAW",
  OFF: "ВЫКЛ",
  Original: "Исходный размер",
  auto: "Авто",
  none: "Выкл.",
  "nearest-exact": "Ближайший",
  bilinear: "Билинейное",
  area: "По площади",
  bicubic: "Бикубическое",
  "Auto preserves the aspect ratio when one dimension is set. With both on Auto, the input size or quality profile determines the size.":
    "Если указана одна сторона, «Авто» сохраняет пропорции. Если обе стороны в режиме «Авто», размер определяет вход или профиль качества.",
}));

function combo(key, name) {
  return `<select class="fil-w-select-input" data-field="${key}" aria-label="${name}"></select>`;
}

function number(key, caption, min, max, step) {
  return `<div class="fil-w-numfield"><div class="fil-w-num-wrap">
    <input type="number" class="fil-w-num" data-field="${key}" aria-label="${caption}"
      min="${min}" max="${max}" step="${step}"></div></div>`;
}

function stage(index, name, path) {
  const prefix = "stage" + index + "_";
  return `<section class="stage" aria-label="${name}">
    <div class="title"><div class="right"><div class="badge">${icon(path)}</div>${name}</div><span>0${index}</span></div>
    ${number(prefix + "steps", "Steps", 2, 10000, 1)}
    ${number(prefix + "cfg", "CFG", 0, 100, .1)}
    <label><span data-stage-copy>Sampler</span>${combo(prefix + "sampler_name",name + " sampler")}</label>
    <label><span data-stage-copy>Scheduler</span>${combo(prefix + "scheduler",name + " scheduler")}</label>
  </section>`;
}

const template = `
  <div class="row seed">
    <label data-stage-copy>Seed</label>
    <div class="fields">
      <input data-field="seed" aria-label="Seed" inputmode="numeric">
      <button data-delta="-1" aria-label="Decrease seed">−</button>
      <button data-delta="1" aria-label="Increase seed">+</button>
      <button type="button" class="fil-new-fixed-seed" title="New fixed random seed" aria-label="New fixed random seed"></button>
      <button data-seed-mode></button>
    </div>
    <div class="seg"><button data-mode="manual" data-stage-copy>Manual</button><button data-mode="auto" data-stage-copy>Auto</button></div>
  </div>
  <div class="content">
    <div class="handoff">
      <div class="row"><strong data-stage-copy>Handoff</strong><input class="pct" aria-label="Handoff percent" inputmode="decimal"></div>
      <div class="manual">
        <div class="lane"><div class="track"></div><div class="knob"></div>
          <input type="range" min="0" max="100" step="0.01" data-field="handoff_percent" aria-label="Handoff">
        </div>
        <div class="row flow"><span>01 · RAW</span><small></small><span>TURBO · 02</span></div>
      </div>
      <div class="auto" hidden><div class="row"><span data-stage-copy>Profile</span>${combo("auto_profile","Quality profile")}</div><p class="note"></p></div>
    </div>
    <div class="pair">
      ${stage(1, "RAW", "M2 8l10-5 10 5-10 5Zm0 4 10 5 10-5M2 16l10 5 10-5")}
      ${stage(2, "Turbo", "M13 2 4 14h7l-1 8 10-13h-8Z")}
    </div>
    <button class="summary" aria-expanded="false">
      <span class="right">${icon("M6 9l6 6 6-6")}<span data-stage-copy>Advanced</span></span><span class="note"></span>
    </button>
    <div class="fold" inert><div><div class="extra">
      <label class="dimension"><span data-stage-copy>Width</span><input data-field="final_width" type="number" min="0" max="16384" step="8" placeholder="Auto"></label>
      <button type="button" class="swap-size" aria-label="Swap width and height" title="Swap width and height">${icon("M3 8h17l-4-4M21 16H4l4 4")}</button>
      <label class="dimension"><span data-stage-copy>Height</span><input data-field="final_height" type="number" min="0" max="16384" step="8" placeholder="Auto"></label>
      <button type="button" class="reset-size" aria-label="Reset size" title="Reset width and height to Auto">${icon("M4 10a8 8 0 1 1 1 7M4 4v6h6")}</button>
      <label class="extra-row"><span class="right">${icon("M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5M4 4l5 5m11 11-5-5")}<span data-stage-copy>Latent resize</span></span>${combo("upscale_method","Latent resize")}</label>
      <label class="extra-row"><span class="right">${icon("M13 2 4 14h7l-1 8 10-13h-8Z")}<span data-stage-copy>Zero negative</span><small>Turbo</small></span><input data-field="zero_negative_stage2" type="checkbox" role="switch"></label>
    </div></div></div>
  </div>
  <footer><div class="right">${icon("M2 12Q12 -3 22 12Q12 27 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0")}<span data-stage-copy>Live preview</span></div>
    ${combo("preview_method","Live preview")}</footer>`;

// Python's round() resolves halfway cases to the even integer.
function splitStep(steps, percent) {
  const x = steps * percent / 100;
  const step = x % 1 === .5 && Math.floor(x) % 2 === 0 ? Math.floor(x) : Math.round(x);
  return Math.max(1, Math.min(steps - 1, step));
}

export function attachTwoStage(node, host, controller) {
  const state = controller.state.nodeState;
  const { state: locale } = useI18n();
  const label = value => locale.lang === "ru" ? russian.get(value) ?? value : value;
  const panel = document.createElement("div");
  panel.dataset.filStagePanel = "";
  panel.innerHTML = template;
  const one = selector => panel.querySelector(selector);
  const fields = [...panel.querySelectorAll("[data-field]")];
  const modes = [...panel.querySelectorAll("[data-mode]")];
  const stages = [...panel.querySelectorAll(".stage")];
  const seed = one('[data-field="seed"]');
  const dice = one(".fil-new-fixed-seed");
  const seedMode = one("[data-seed-mode]");
  const percent = one(".pct");
  const swapSize = one(".swap-size");
  const resetSize = one(".reset-size");
  const dimensions = ["final_width", "final_height"];
  const autoSizeHelp = "Auto preserves the aspect ratio when one dimension is set. With both on Auto, the input size or quality profile determines the size.";
  const linked = key => inputConnected(node, key);
  const widget = key => node.widgets.find(w => w.name === key);
  const read = key => widget(key)?.value ?? state[key];
  const text = (element, value) => {
    if (element.textContent !== value) element.textContent = value;
  };
  const fixedText = [...panel.querySelectorAll("[data-stage-copy]")].map(el => [el, el.textContent]);
  const fixedAttributes = ["aria-label", "title"].flatMap(attribute =>
    [...panel.querySelectorAll(`[${attribute}]`)].map(el => [el, attribute, el.getAttribute(attribute)]));
  for (const select of panel.querySelectorAll("select")) {
    const key = select.dataset.field;
    const values = widget(key)?.options?.values;
    for (const v of Array.isArray(values) ? values : [read(key)]) {
      select.add(new Option(key === "auto_profile" ? profiles[v]?.[0] ?? v : v, v));
    }
  }

  function localize() {
    panel.lang = locale.lang;
    for (const [el, value] of fixedText) text(el, label(value));
    for (const [el, attr, value] of fixedAttributes) el.setAttribute(attr, label(value));
    for (const select of panel.querySelectorAll("select")) {
      const { field } = select.dataset;
      if (field.startsWith("stage")) continue;
      for (const option of select.options)
        option.textContent = label(field === "auto_profile" ? profiles[option.value]?.[0] ?? option.value : option.value);
    }
    refresh();
  }
  const stopLanguageWatch = watch(() => locale.lang, localize, { flush: "sync" });

  let previous, seedIconMode;
  function refresh() {
    const auto = read("settings_mode") === "auto";
    const [,budget, turboSteps, scale] = profiles[read("auto_profile")] ?? profiles.maximum_detail;
    const x = Number(read("handoff_percent"));
    const steps = Number(read("stage1_steps"));
    const external = linked("handoff_percent") || linked("settings_mode");
    const off = [!auto && !external && x === 0, !auto && !external && x === 100];
    const preset = {stage1_cfg:3.5, stage2_cfg:1, stage2_steps:turboSteps,
      stage1_sampler_name:"euler",stage2_sampler_name:"euler",stage1_scheduler:"simple",stage2_scheduler:"simple"};
    for (const field of fields) {
      const key = field.dataset.field;
      const stage = key.startsWith("stage1_") ? 0 : key.startsWith("stage2_") ? 1 : -1;
      const driven = linked(key);
      const disabled = driven || (stage >= 0 && (auto || off[stage])) || (key === "zero_negative_stage2" && off[1]);
      if (field.disabled !== disabled) field.disabled = disabled;
      const value = auto && !driven && key in preset ? preset[key] : read(key);
      if (dimensions.includes(key)) {
        field.title = label(driven ? "Connected input" : autoSizeHelp);
        field.placeholder = label(driven ? "Linked" : "Auto");
        const shown = driven || !Number(value) ? "" : String(value);
        if (document.activeElement !== field && field.value !== shown) field.value = shown;
        continue;
      }
      field.title = driven ? label("Connected input") : "";
      if (field.type === "checkbox") field.checked = Boolean(value);
      else if (document.activeElement !== field && field.value !== String(value)) field.value = value;
    }
    if (seed.disabled) seed.value = label("Connected");
    for (const button of panel.querySelectorAll("[data-delta]")) button.disabled = seed.disabled;
    const mode = read("control_after_generate") ?? "fixed";
    const modeLabel = label(mode);
    if (seedMode.title !== modeLabel) {
      seedMode.title = modeLabel;
      seedMode.setAttribute("aria-label", modeLabel);
    }
    if (seedIconMode !== mode) {
      seedIconMode = mode;
      seedMode.innerHTML = icon(seedIcons[mode] ?? seedIcons.fixed);
    }
    seedMode.disabled = seed.disabled || linked("control_after_generate");
    dice.disabled = seedMode.disabled;
    for (const b of modes) {
      const active = b.dataset.mode === read("settings_mode");
      b.disabled = linked("settings_mode");
      b.classList.toggle("on", active);
      b.setAttribute("aria-pressed", String(active));
    }
    one(".manual").hidden = auto;
    one(".auto").hidden = !auto;
    percent.disabled = auto || external;
    if (document.activeElement !== percent)
      percent.value = auto ? label("Auto") : external ? label("Linked") : x.toFixed(2) + "%";
    one(".lane").style.setProperty("--x", x + "%");
    const step = splitStep(steps, x);
    text(one(".flow small"), external || linked("stage1_steps") ? label("Driven by input") :
      off[0] ? label("Turbo only") : off[1] ? label("RAW only") : locale.lang === "ru"
        ? `RAW · шаг ${step} из ${steps}` : `RAW · step ${step} of ${steps}`);
    text(one(".auto p"), locale.lang === "ru"
      ? `Цель ≈ ${budget} шагов · переход по сигме` : `Target ≈ ${budget} steps · Handoff by sigma`);
    stages.forEach((s,i) => {
      s.classList.toggle("off",off[i]);
      text(s.querySelector(".title span"), off[i] ? label("OFF") : "0" + (i+1));
    });
    const w = linked("final_width") ? label("Linked") : read("final_width");
    const h = linked("final_height") ? label("Linked") : read("final_height");
    swapSize.disabled = dimensions.some(linked) || Number(w) === Number(h);
    resetSize.disabled = dimensions.some(linked) || !(Number(w) || Number(h));
    const resolution = w || h ? (w || label("Auto")) + " × " + (h || label("Auto")) : auto ? scale + "×" : label("Original");
    const resizeMode = label(linked("upscale_method") ? "Linked" : read("upscale_method"));
    text(one(".summary .note"), resolution + "  ·  " + resizeMode +
      (read("zero_negative_stage2") && !off[1] ? "  ·  " + label("Zero negative") : ""));
  }

  function write(key, value) {
    if (linked(key)) return;
    if (read(key) !== value) {
      state[key] = value;
      node.graph?.change();
    }
    refresh();
  }
  const unbindSeedEscape = bindNumericEscape(seed, () => {
    seed.value = String(read("seed"));
    seed.blur();
  });
  panel.addEventListener("input", e => {
    const f = e.target;
    if (f.disabled || !f.dataset.field || f.type !== "range" && !f.matches(".fil-w-num")) return;
    if (Number.isFinite(f.valueAsNumber) && f.validity.valid) write(f.dataset.field,f.valueAsNumber);
  });
  panel.addEventListener("change", e => {
    const f = e.target;
    const key = f.dataset.field;
    if (f.disabled || !key) return;
    if (f === seed && f.value === String(read(key))) return;
    if (f.type === "checkbox") write(key,f.checked);
    else if (f.tagName === "SELECT") write(key,f.value);
    else {
      const raw = Number(f.value);
      if (!Number.isFinite(raw)) { f.value = read(key); return; }
      const step = Number(f.step || 1);
      const value = Math.min(Number(f.max || Number.MAX_SAFE_INTEGER), Math.max(Number(f.min || 0), Math.round(raw / step) * step));
      f.value = Number(value.toFixed(2));
      write(key, Number(f.value));
    }
  });
  panel.addEventListener("keydown", e => {
    e.stopPropagation();
    if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.type !== "range") e.target.blur();
  });
  panel.addEventListener("focusout", e => {
    if (dimensions.includes(e.target.dataset.field)) refresh();
  });
  swapSize.onclick = () => {
    if (swapSize.disabled || dimensions.some(linked)) return;
    const [width,height] = dimensions.map(read);
    state.final_width = height;
    state.final_height = width;
    node.graph?.change();
    refresh();
  };
  resetSize.onclick = () => {
    if (resetSize.disabled || dimensions.some(linked)) return;
    for (const key of dimensions) state[key] = 0;
    node.graph?.change();
    refresh();
  };
  panel.addEventListener("pointerdown", e => e.stopPropagation());
  percent.onfocus = () => percent.select();
  percent.onblur = () => {
    const v = Number(percent.value.replace("%","").replace(",","."));
    if (!percent.disabled && Number.isFinite(v)) write("handoff_percent", Math.min(100,Math.max(0,Math.round(v*100)/100)));
    refresh();
  };
  for (const b of modes) b.onclick = () => write("settings_mode", b.dataset.mode);
  for (const b of panel.querySelectorAll("[data-delta]")) b.onclick = () => {
    const value = Number(read("seed")) + Number(b.dataset.delta);
    if (Number.isSafeInteger(value) && value >= 0) write("seed",value);
  };
  dice.onclick = () => {
    if (linked("seed") || linked("control_after_generate")) return;
    state.seed = randomSeed(widget("seed"), Number(read("seed")));
    state.control_after_generate = "fixed";
    node.graph?.change();
    refresh();
  };
  seedMode.onclick = () => {
    const choices = widget("control_after_generate")?.options?.values ?? Object.keys(seedIcons);
    write("control_after_generate", choices[(choices.indexOf(read("control_after_generate"))+1)%choices.length]);
  };
  const advanced = one(".summary"), fold = one(".fold");
  function expand(open) {
    fold.classList.toggle("open",open);
    fold.inert = !open;
    advanced.setAttribute("aria-expanded",String(open));
  }
  expand(Boolean(controller.state.ui.twoStageAdvanced));
  advanced.onclick = () => {
    const open = !fold.classList.contains("open");
    controller.state.ui.twoStageAdvanced = open;
    expand(open);
    node.graph?.change();
  };
  // The host normally observes the original Vue component. Publish the
  // visible panel's size changes too, including the end of a CSS transition.
  const resize = new ResizeObserver(() => {
    const height = panel.offsetHeight + "px";
    if (panel.style.getPropertyValue("--stage-height") !== height)
      panel.style.setProperty("--stage-height", height);
  });
  let detach;
  function sync() {
    const shell = host.querySelector(".fil-node-shell");
    if (!shell) return;
    if (panel.parentElement !== shell) {
      shell.append(panel);
      localize();
      detach?.();
      detach = attachPreviewControls(panel, node);
      resize.observe(panel);
      if (node.size[0] < 496) node.setSize([496, node.computeSize()[1]]);
    }
    const signature = JSON.stringify([fields.map(f => read(f.dataset.field)),read("settings_mode"),read("control_after_generate"),node.inputs.map((_, index) => inputLinkId(node, index))]);
    if (signature !== previous) { previous = signature; refresh(); }
  }
  sync();
  return {sync, dispose() { unbindSeedEscape(); stopLanguageWatch(); resize.disconnect(); detach?.(); panel.remove(); }};
}
