import { usePanelText } from "@/composables/usePanelText";
import { isStagePreview } from "./stage-id.js";
import { watch, watchEffect } from "vue";
import { useI18n } from "@/composables/useI18n";
import { createSallyJellyMotion } from "../jelly/jelly-sally-motion.js";
import { widgetMotionPreference } from "../jelly/widget-motion.js";
import { attachSelects, ease, motionOn } from "./preview-select.js";

// Keep ordinary values easy to reach by dragging. The exact editor and
// keyboard still use the limits declared by the underlying widget.
function samplingTrackMax(node, min, max, step) {
  if (node.type === "FiLHighResFix" && min === 1 && max === 10000 && step === 1) return 100;
  if (node.type === "FiLModelResolution") return max;
  if (isStagePreview(node)) {
    if (min === 2 && max === 10000 && step === 1) return 100;
    if (min === 0 && max === 100 && step === .1) return 10;
  }
  if (node.type === "FiLUltimateUpscale" && min === 0 && max === 30 && step === .1) return 10;
  if (["FiLKrea2TiledDiffusion", "FiLUltimateUpscale"].includes(node.type)
    && min === 1 && max === 100 && step === 1) return max;
  return undefined;
}

function jellyField(row, native, node) {
  if (!row) return;
  const min = Number(native.min);
  const max = Number(native.max);
  const step = Number(native.step);
  const readExternal = () => row.classList.contains("fil-mp-track") ? native.closest(".target").textContent.trim()
    : row.matches(".fil-krea2-field > .fil-w-numfield")
    ? row.parentElement.querySelector(":scope > label")?.textContent?.trim() : undefined;
  const externalLabel = readExternal();
  const readTitle = () => native.getAttribute("aria-label") || row.querySelector("label, .fil-w-num-inline-label")?.textContent?.trim() || readExternal();
  let title = readTitle();
  const samplingLimit = samplingTrackMax(node, min, max, step);
  const ordinaryRange = max > min && min >= -10 && max <= 10 && step >= .01 && step <= .5
    && !/seed|width|height|pixels|steps|count|ширин|высот|шаг/i.test(title);
  if (!title || (!ordinaryRange && samplingLimit === undefined)) return;
  const trackMax = samplingLimit ?? max;
  const hasExtendedRange = trackMax < max;
  const events = new AbortController();
  const options = { signal: events.signal };
  const caption = document.createElement("span");
  caption.textContent = title;
  caption.className = "fil-ui-preview-caption";
  const control = document.createElement("span");
  control.className = "fil-jelly fil-ui-preview-jelly";
  const tr = usePanelText();
  const hint = () => hasExtendedRange
    ? tr(`Drag up to ${trackMax}. Enter or double-click to type up to ${max}.`,
      `Ползунок до ${trackMax}. Для ввода до ${max} нажми Enter или дважды щёлкни.`)
    : tr("Enter or double-click to type", "Для ввода нажми Enter или дважды щёлкни");
  let editHint = hint();
  control.title = `${title} · ${editHint}`;
  control.innerHTML = `
    <span class="fil-jelly__slider">
      <span class="fil-jelly__rail" aria-hidden="true">
        <span class="fil-jelly__track"></span><span class="fil-jelly__fill"></span>
        <span class="fil-jelly__marker"><span class="fil-jelly__shape">
          <span class="fil-jelly__number"><span></span></span>
        </span></span>
      </span>
      <input type="range">
    </span>`;
  if (externalLabel) row.dataset.filUiPreviewJellyPaired = "";
  else row.append(caption);
  row.append(control);
  row.dataset.filUiPreviewJelly = "";
  const range = control.querySelector("input");
  const rail = control.querySelector(".fil-jelly__rail");
  const number = control.querySelector(".fil-jelly__number");
  const decimals = String(step).split(".")[1]?.length ?? 0;
  const display = number => String(Number(number.toFixed(decimals)));
  range.setAttribute("aria-label", title);
  range.setAttribute("aria-description", editHint);
  if (hasExtendedRange) range.setAttribute("aria-valuemax", String(max));
  // Keep the original value even when an existing decimal is not on the HTML
  // range's min-based step grid. Snap only during deliberate user interaction.
  Object.assign(range, { min, max: trackMax, step: "any" });
  let value = Number(native.value);
  const motion = createSallyJellyMotion(rail, control.querySelector(".fil-jelly__shape"),
    number, percent => {
      const current = value > trackMax ? value : min + (trackMax - min) * percent / 100;
      if (native.dataset.field?.match(/^stage[12]_cfg$/) && isStagePreview(node))
        return current.toFixed(1);
      if (node.type === "FiLModelResolution") return display(current);
      if (externalLabel && max === 8) return display(current) + "×";
      if (externalLabel && max === 1) return current.toFixed(2);
      return display(current);
    },
    widgetMotionPreference(rail, true));
  let position = 0;
  let editing = false;
  let exactStart;
  let clearExactStart;
  let release;

  function show(animate = false) {
    const target = 100 * (range.valueAsNumber - min) / (trackMax - min);
    if (animate) motion.move(target - position, rail.clientWidth / 100);
    position = target;
    rail.style.setProperty("--position", `${target}%`);
    motion.setValue(target);
    const formatted = display(value);
    number.toggleAttribute("data-fil-jelly-long-value", formatted.length > 4);
    range.setAttribute("aria-valuetext", formatted);
    if (hasExtendedRange) range.setAttribute("aria-valuenow", formatted);
  }
  function syncLabel() {
    const next = readTitle();
    if (!next || (next === title && editHint === hint())) return;
    editHint = hint();
    range.setAttribute("aria-description", editHint);
    title = next;
    caption.textContent = next;
    range.setAttribute("aria-label", next);
    control.title = next + " · " + editHint;
  }
  function sync() {
    if (editing) return;
    range.disabled = native.disabled;
    value = Number(native.value);
    range.value = String(value);
    show();
  }
  function edit() {
    clearTimeout(clearExactStart);
    exactStart = native.value;
    editing = true;
    row.dataset.filUiPreviewExact = "";
    native.focus();
    native.select();
  }
  function commit(nextValue) {
    value = Math.max(min, Math.min(max, nextValue));
    native.value = display(value);
    value = Number(native.value);
    range.value = native.value;
    native.dispatchEvent(new Event("input", { bubbles: true }));
    native.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", cancelable: true }));
    show(motionOn());
    node.graph?.change();
  }
  range.addEventListener("input", () => {
    const raw = range.valueAsNumber;
    commit(raw === min || raw === trackMax ? raw : min + Math.round((raw - min) / step) * step);
  }, options);
  range.addEventListener("pointerdown", event => {
    event.stopPropagation();
    if (!event.isPrimary || event.button !== 0) return;
    range.setPointerCapture(event.pointerId);
    if (motionOn()) motion.setRaised(true);
  }, options);
  range.addEventListener("lostpointercapture", () => motion.setRaised(false), options);
  range.addEventListener("dblclick", edit, options);
  range.addEventListener("keydown", event => {
    if (["Enter", "F2"].includes(event.key)) { event.preventDefault(); event.stopPropagation(); edit(); }
    if (!/^(Arrow|Page|Home|End)/.test(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const up = ["ArrowRight", "ArrowUp", "PageUp"].includes(event.key);
    const multiplier = event.shiftKey || event.key.startsWith("Page") ? 10 : 1;
    let nextValue = value + (up ? 1 : -1) * multiplier * step;
    if (event.key === "Home") nextValue = min;
    if (event.key === "End") nextValue = max;
    if (motionOn()) {
      motion.setRaised(true);
      clearTimeout(release);
      release = setTimeout(() => motion.setRaised(false), 160);
    }
    commit(nextValue);
  }, options);
  native.addEventListener("keydown", event => {
    if (event.key !== "Escape" || exactStart === undefined) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    // The host can blur focused inputs during its capture-phase Escape
    // shortcut. Restore the value from before opening the exact editor.
    commit(Number(exactStart));
    native.blur();
  }, { ...options, capture: true });
  native.addEventListener("blur", () => {
    if (!editing) return;
    editing = false;
    clearExactStart = setTimeout(() => { exactStart = undefined; }, 0);
    delete row.dataset.filUiPreviewExact;
    queueMicrotask(() => { sync(); if (native.isConnected && document.activeElement === document.body) range.focus(); });
  }, options);
  sync();
  return {
    sync,
    syncLabel,
    dispose() {
      events.abort();
      clearTimeout(clearExactStart);
      clearTimeout(release);
      motion.destroy();
      delete row.dataset.filUiPreviewJelly;
      delete row.dataset.filUiPreviewJellyPaired;
      delete row.dataset.filUiPreviewExact;
      caption.remove();
      control.remove();
    },
  };
}

export function watchComboClose(panel, above) {
  const list = panel.querySelector(".fil-combo-list");
  let scroll = list?.scrollTop ?? 0;
  const remember = () => { scroll = list.scrollTop; };
  list?.addEventListener("scroll", remember, { passive: true });
  let ghost;
  const observer = new MutationObserver(() => {
    if (panel.isConnected) return;
    observer.disconnect();
    list?.removeEventListener("scroll", remember);
    if (!motionOn() || document.activeElement?.closest(".fil-combo-panel, .fil-ui-preview-picker")) return;
    const snapshot = panel.cloneNode(true);
    ghost = snapshot;
    snapshot.dataset.filUiPreviewExit = "";
    snapshot.setAttribute("aria-hidden", "true");
    snapshot.inert = true;
    document.body.append(snapshot);
    const snapshotList = snapshot.querySelector(".fil-combo-list");
    if (snapshotList) snapshotList.scrollTop = scroll;
    const remove = () => snapshot.remove();
    snapshot.animate([{ opacity: 1, translate: "0 0" }, { opacity: 0, translate: `0 ${above ? 6 : -6}px` }],
      { duration: 170, easing: "ease-in-out", fill: "both" }).finished.then(remove, remove);
  });
  observer.observe(document.body, { childList: true });
  return () => {
    observer.disconnect();
    list?.removeEventListener("scroll", remember);
    ghost?.remove();
  };
}

function seedPreview(host, node, signal) {
  const { t, state: locale } = useI18n();
  const mode = document.createElement("div");
  mode.className = "fil-preview-seed-mode";
  mode.setAttribute("role", "group");
  mode.innerHTML = '<button type="button"></button><button type="button"></button>';
  const [random, fixed] = mode.children;
  const hint = document.createElement("span");
  hint.className = "fil-preview-seed-hint";
  hint.setAttribute("aria-hidden","true");
  const stopLabels = watchEffect(() => {
    const ru = locale.lang === "ru";
    mode.lang = locale.lang;
    mode.setAttribute("aria-label", t("sd_preview_mode", ru ? "Режим сида" : "Seed mode"));
    random.textContent = t("sd_preview_random", ru ? "Случайный" : "Random");
    fixed.textContent = t("sd_preview_fixed", ru ? "Задан" : "Fixed");
    random.title = t("sd_preview_random_tt", ru ? "Новое число при каждом запуске" : "Generate a new seed at each run");
    fixed.title = t("sd_preview_fixed_tt", ru ? "Сохранить число для следующих запусков" : "Keep the seed for the next runs");
    hint.textContent = t("sd_preview_pending", ru ? "При запуске" : "On run");
  });
  let previous, animation, copy;
  random.addEventListener("click", () => host.querySelector(".fil-seed-actions button")?.click(), {signal});
  fixed.addEventListener("click", () => {
    const state = node._filSeedState?.nodeState;
    if (!state || !host.querySelector(".fil-seed-display")?.readOnly) return;
    const widget = node.widgets.find(w => w.name === "seed");
    if (widget) widget.value = state.seed;
    // Let the native useLast handler commit the restored value through Vue.
    host.querySelectorAll(".fil-seed-actions button")[1]?.click();
    node.graph?.change();
  }, {signal});
  signal.addEventListener("abort", () => {
    stopLabels();
    animation?.cancel();
    mode.remove();
    hint.remove();
    if (copy) copy.disabled = false;
  }, {once:true});
  return () => {
    const input = host.querySelector(".fil-seed-display");
    if (!input) return;
    if (mode.parentElement !== input.parentElement) input.before(mode, hint);
    const auto = input.readOnly;
    random.setAttribute("aria-pressed", String(auto));
    fixed.setAttribute("aria-pressed", String(!auto));
    hint.hidden = !auto;
    const actions = host.querySelectorAll(".fil-seed-actions button");
    copy = actions[3];
    if (copy && copy.disabled !== auto) copy.disabled = auto;
    for (const button of actions) {
      if (button.title) button.setAttribute("aria-label",button.title);
      button.toggleAttribute("data-fil-copied", button.textContent.includes("✔"));
    }
    input.classList.toggle("fil-preview-seed-long",input.value.length > 14);
    if (previous !== undefined && previous !== input.value && document.activeElement !== input && motionOn()) {
      animation?.cancel();
      animation = (auto ? hint : input).animate(
        [{opacity:0,translate:"0 8px"},{opacity:1,translate:"0 0"}],
        {duration:230,easing:ease});
    }
    previous = input.value;
  };
}

export function attachPreviewControls(host, node) {
  const events = new AbortController();
  const { signal } = events;
  const fields = new Map();
  const refreshSeed = node.type === "FiLSeed" ? seedPreview(host,node,signal) : null;
  let mpTrack;
  let mpLimits;
  const tr = usePanelText();
  const expandTitle = open => open ? tr("Collapse prompt", "Свернуть промпт") : tr("Expand prompt", "Развернуть промпт");
  let expand;
  let frame;
  let sectionFrame;
  let sectionMotion;
  let pickerFrame;
  let cleanPicker;
  attachSelects(host, signal);

  function refresh() {
    frame = undefined;
    refreshSeed?.();
    if (isStagePreview(node)) for (const field of fields.values()) field?.syncLabel();
    if (node.type === "FiLModelResolution") {
      const input = host.querySelector(".target input[type=number]");
      const slider = host.querySelector("input.slider");
      if (input && slider) {
        const limits = [input.min,input.max,input.step].join("/");
        if (limits !== mpLimits || !fields.has(input) || !host.contains(mpTrack)) {
          fields.get(input)?.dispose();
          mpTrack?.remove();
          mpTrack = document.createElement("div");
          mpTrack.className = "fil-mp-track";
          slider.after(mpTrack);
          fields.set(input,jellyField(mpTrack,input,node));
          mpLimits = limits;
        }
      }
    }
    if (node.type === "FiLKrea2TiledDiffusion") {
      const panel = host.querySelector(".fil-krea2-root");
      for (const label of panel?.querySelectorAll(".fil-w-label") ?? []) {
        const name = label.textContent.trim().replace(/^[^\p{L}\p{N}]+/u, "");
        label.dataset.kreaLabel = name === "Upscale Factor" ? "Upscale" : name;
      }
      const prompt = panel?.querySelector(":scope > .fil-krea2-field:has(textarea)");
      if (prompt && !prompt.contains(expand ?? null)) {
        expand = document.createElement("button");
        expand.type = "button";
        expand.className = "fil-krea-expand";
        expand.setAttribute("aria-expanded", "false");
        expand.title = expandTitle(false);
        expand.textContent = "⤢";
        expand.addEventListener("click", () => {
          const open = expand.getAttribute("aria-expanded") !== "true";
          expand.setAttribute("aria-expanded", String(open));
          expand.title = expandTitle(open);
          expand.textContent = open ? "⤡" : "⤢";
        }, { signal });
        prompt.append(expand);
      }
    }
    for (const [native, field] of fields) {
      if (host.contains(native)) field.sync();
      else { field.dispose(); fields.delete(native); }
    }
    for (const native of host.querySelectorAll(".fil-w-num[min][max][step]")) {
      if (fields.has(native) || native.closest("[data-fil-ui-preview-jelly]")) continue;
      const field = jellyField(native.closest(".fil-w-numfield"), native, node);
      if (field) fields.set(native, field);
    }
  }

  const schedule = () => {
    if (frame === undefined) frame = requestAnimationFrame(refresh);
  };
  // Vue patches the original fields. Update their custom controls afterwards,
  // without recreating sliders or touching the current edit and graph values.
  const { state: locale } = useI18n();
  const stopLocale = watch(() => locale.translations, () => {
    if (expand) expand.title = expandTitle(expand.getAttribute("aria-expanded") === "true");
    for (const field of fields.values()) field?.syncLabel();
    if (node.type === "FiLKrea2TiledDiffusion") schedule();
  }, { flush: "post" });
  const observer = new MutationObserver(schedule);
  observer.observe(host, { subtree: true, childList: true, characterData:node.type === "FiLSeed",
    attributes: true, attributeFilter: isStagePreview(node) ? ["disabled", "aria-label"] : refreshSeed ? ["readonly","title"] :
      node.type === "FiLModelResolution" ? ["disabled","min","max"] : ["disabled"] });
  if (node.type === "FiLModelResolution") {
    host.addEventListener("input", schedule, { signal });
    host.addEventListener("click", schedule, { signal });
  }
  host.addEventListener("change", schedule, { signal });
  host.addEventListener("focusout", schedule, { signal });
  schedule();

  host.addEventListener("click", event => {
    const header = event.target.closest(".fil-w-section, summary");
    const panel = header?.closest(".fil-node-shell")?.firstElementChild;
    if (!panel || !motionOn()) return;
    const before = panel.offsetHeight;
    sectionMotion?.cancel();
    cancelAnimationFrame(sectionFrame);
    // Nodes 2.0 can keep the previous widget height through Vue's first layout.
    let remaining = 5;
    function animateSection() {
      if (!panel.isConnected || signal.aborted) return;
      const after = panel.offsetHeight;
      if (before === after) {
        if (--remaining) sectionFrame = requestAnimationFrame(animateSection);
        return;
      }
      sectionMotion = panel.animate(
        [{ height: `${before}px`, overflow: "clip" }, { height: `${after}px`, overflow: "clip" }],
        { duration: 200, easing: ease },
      );
    }
    sectionFrame = requestAnimationFrame(animateSection);
  }, { capture: true, signal });

  // Non-searchable combos keep focus on the trigger when Vue teleports the list.
  function bindCombo(trigger) {
    if (!trigger) return;
    cancelAnimationFrame(pickerFrame);
    pickerFrame = requestAnimationFrame(() => {
      if (!trigger.isConnected || trigger.getAttribute("aria-expanded") !== "true") return;
      const panel = document.querySelector(".fil-combo-panel:not([data-fil-ui-preview-combo]):not([inert])");
      if (!panel) return;
      const anchor = trigger.getBoundingClientRect();
      const width = Number.parseFloat(panel.style.width);
      const expectedLeft = Math.min(anchor.left, Math.max(12, innerWidth - width - 12));
      const above = Math.abs(Number.parseFloat(panel.style.bottom) - (innerHeight - anchor.top + 4)) < 1;
      const below = Math.abs(Number.parseFloat(panel.style.top) - (anchor.bottom + 4)) < 1;
      if (Math.abs(Number.parseFloat(panel.style.left) - expectedLeft) >= 1 || !(above || below)) return;
      cleanPicker?.();
      panel.dataset.filUiPreviewCombo = above ? "above" : "below";
      cleanPicker = watchComboClose(panel, above);
    });
  }
  const comboObserver = new MutationObserver(records => {
    for (const { target } of records) {
      if (target.matches('.fil-combo-trigger[aria-expanded="true"]')) bindCombo(target);
    }
  });
  comboObserver.observe(host, { subtree: true, attributeFilter: ["aria-expanded"] });

  return () => {
    events.abort();
    observer.disconnect();
    stopLocale();
    comboObserver.disconnect();
    expand?.remove();
    mpTrack?.remove();
    for (const label of host.querySelectorAll("[data-krea-label]")) delete label.dataset.kreaLabel;
    cancelAnimationFrame(frame);
    cancelAnimationFrame(pickerFrame);
    cancelAnimationFrame(sectionFrame);
    sectionMotion?.cancel();
    cleanPicker?.();
    for (const field of fields.values()) field.dispose();
  };
}
