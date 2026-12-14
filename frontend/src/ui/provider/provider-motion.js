import { usePanelText } from "@/composables/usePanelText";
const jellyModule = Promise.all([
  import("../jelly/jelly-sally-motion.js"),
  import("../jelly/widget-motion.js"),
]).then(([engine, settings]) => ({ ...engine, ...settings })).catch(() => null);
const easeOut = "cubic-bezier(.22, 1, .36, 1)";
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

function motionEnabled() {
  return !reduceMotion.matches && document.documentElement.dataset.filMotion !== "off";
}

function shortLabel(text) {
  return text.replace(/^[^\p{L}\p{N}]+/u, "");
}

function attachJellyField(row, { createSallyJellyMotion, widgetMotionPreference }, notifyChange) {
  const native = row.querySelector(".fil-w-num");
  const label = native?.getAttribute("aria-label");
  if (!label || !native.hasAttribute("min") || !native.hasAttribute("max")) return null;

  const min = Number(native.getAttribute("min"));
  const max = Number(native.getAttribute("max"));
  const step = Number(native.getAttribute("step") ?? 1);
  if (!(max > min && step > 0)) return null;

  const caption = document.createElement("span");
  caption.className = "fil-provider-jelly-caption";
  caption.textContent = shortLabel(label);
  const control = document.createElement("span");
  control.className = "fil-jelly fil-provider-jelly";
  control.title = `${caption.textContent} · Enter or double-click to type an exact value`;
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
  const rail = control.querySelector(".fil-jelly__rail");
  const range = control.querySelector("input");
  range.setAttribute("aria-label", caption.textContent);
  Object.assign(range, { min, max, step });
  const decimals = String(step).split(".")[1]?.length ?? 0;
  const display = value => String(Number(value.toFixed(decimals)));
  const motion = createSallyJellyMotion(
    rail,
    control.querySelector(".fil-jelly__shape"),
    control.querySelector(".fil-jelly__number"),
    percent => display(min + Math.round((max - min) * percent / 100 / step) * step),
    widgetMotionPreference(rail, true),
  );
  let position = 0;
  let pointer;
  let keyboardTimer;
  let returnFocus = false;
  const events = new AbortController();
  const options = { signal: events.signal };

  function show(value, animate = false) {
    const target = 100 * (value - min) / (max - min);
    if (animate) motion.move(target - position, rail.clientWidth / 100);
    position = target;
    rail.style.setProperty("--position", `${position}%`);
    motion.setValue(position);
    range.setAttribute("aria-valuetext", display(value));
  }

  const tr = usePanelText();
  function sync() {
    const next = shortLabel(native.getAttribute("aria-label") || label);
    if (caption.textContent !== next) {
      caption.textContent = next;
      range.setAttribute("aria-label", next);
    }
    control.title = next + " · " + tr("Enter or double-click to type an exact value", "Для точного ввода нажми Enter или дважды щёлкни");
    range.disabled = native.disabled;
    range.value = native.value;
    show(range.valueAsNumber);
  }

  function edit() {
    row.classList.add("fil-provider-jelly-exact");
    native.focus();
    native.select();
  }

  range.addEventListener("input", () => {
    // Let FilNumberInput commit and clamp the value through its existing v-model.
    native.value = range.value;
    native.dispatchEvent(new Event("input", { bubbles: true }));
    native.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", cancelable: true }));
    show(range.valueAsNumber, motionEnabled());
    notifyChange();
  }, options);
  range.addEventListener("pointerdown", event => {
    event.stopPropagation();
    if (!event.isPrimary || event.button !== 0) return;
    pointer = event.pointerId;
    range.setPointerCapture(pointer);
    if (motionEnabled()) motion.setRaised(true);
  }, options);
  range.addEventListener("lostpointercapture", () => {
    pointer = undefined;
    motion.setRaised(false);
  }, options);
  range.addEventListener("dblclick", event => { event.stopPropagation(); edit(); }, options);
  range.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === "F2") {
      event.preventDefault();
      event.stopPropagation();
      edit();
    } else if (/^(Arrow|Page|Home|End)/.test(event.key)) {
      event.stopPropagation();
      if (!motionEnabled()) return;
      clearTimeout(keyboardTimer);
      motion.setRaised(true);
      keyboardTimer = setTimeout(() => motion.setRaised(pointer !== undefined), 150);
    }
  }, options);
  native.addEventListener("keydown", event => {
    if (row.classList.contains("fil-provider-jelly-exact") && ["Enter", "Escape"].includes(event.key)) returnFocus = true;
  }, { capture: true, signal: events.signal });
  native.addEventListener("blur", () => {
    row.classList.remove("fil-provider-jelly-exact");
    const refocus = returnFocus;
    returnFocus = false;
    queueMicrotask(() => {
      if (events.signal.aborted) return;
      sync();
      if (refocus) range.focus({ preventScroll: true });
    });
  }, options);

  row.append(caption, control);
  row.classList.add("fil-provider-jelly-row");
  sync();
  return {
    sync,
    finishMotion() { motion.setRaised(false); },
    dispose() {
      events.abort();
      clearTimeout(keyboardTimer);
      motion.destroy();
      caption.remove();
      control.remove();
      row.classList.remove("fil-provider-jelly-row", "fil-provider-jelly-exact");
    },
  };
}

export function attachProviderMotion(host, node) {
  const fields = new Map();
  const events = new AbortController();
  let jelly;
  let model;
  let refreshFrame;
  let toggleFrame;
  let pickerFrame;
  let sectionMotion;
  let selectionMotion;

  function refresh() {
    refreshFrame = undefined;
    const root = host.querySelector(".fil-provider-root");
    for (const [row, field] of fields) {
      if (host.contains(row)) continue;
      field.dispose();
      fields.delete(row);
    }
    if (!root) return;

    if (jelly) {
      for (const row of root.querySelectorAll(".fil-w-numfield")) {
        if (fields.has(row)) { fields.get(row).sync(); continue; }
        const field = attachJellyField(row, jelly, () => node.graph?.change());
        if (field) fields.set(row, field);
      }
    }

    const next = root.querySelector(".model-name")?.textContent.trim();
    if (model && next && next !== model && motionEnabled()) {
      selectionMotion?.cancel();
      selectionMotion = root.querySelector(".picker-trigger-btn")?.animate([
        { boxShadow: "inset 0 0 0 1px var(--fil-ui-accent)", backgroundColor: "var(--fil-ui-tint)" },
        { boxShadow: "inset 0 0 0 1px transparent", backgroundColor: "var(--fil-ui-panelAlt)" },
      ], { duration: 330, easing: easeOut });
    }
    model = next;
  }

  function schedule() {
    if (refreshFrame === undefined) refreshFrame = requestAnimationFrame(refresh);
  }

  function stopMotion() {
    if (motionEnabled()) return;
    sectionMotion?.cancel();
    selectionMotion?.cancel();
    for (const field of fields.values()) field.finishMotion();
  }

  const observer = new MutationObserver(schedule);
  observer.observe(host, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["aria-label"] });
  const settings = new MutationObserver(stopMotion);
  settings.observe(document.documentElement, { attributes: true, attributeFilter: ["data-fil-motion"] });
  reduceMotion.addEventListener("change", stopMotion, { signal: events.signal });

  host.addEventListener("click", ({ target }) => {
    const root = host.querySelector(".fil-provider-root");
    if (!root || !(target instanceof Element)) return;
    if (target.closest(".picker-trigger-btn")) {
      // FilBrowser teleports to body. Mark only the picker opened by this node.
      const existing = new Set(document.querySelectorAll(".fb-backdrop"));
      cancelAnimationFrame(pickerFrame);
      pickerFrame = requestAnimationFrame(() => {
        const picker = [...document.querySelectorAll(".fb-backdrop:has(.pmp-sort)")].find(el => !existing.has(el));
        picker?.setAttribute("data-fil-provider-picker", "");
      });
    }
    if (!target.closest(".fil-w-section") || !motionEnabled()) return;
    const before = root.offsetHeight;
    cancelAnimationFrame(toggleFrame);
    toggleFrame = requestAnimationFrame(() => {
      sectionMotion?.cancel();
      if (!motionEnabled()) return;
      const after = root.offsetHeight;
      if (before === after) return;
      sectionMotion = root.animate([
        { height: `${before}px`, overflow: "clip" },
        { height: `${after}px`, overflow: "clip" },
      ], { duration: 210, easing: easeOut });
    });
  }, { capture: true, signal: events.signal });

  void jellyModule.then(module => {
    if (!events.signal.aborted && module?.createSallyJellyMotion) {
      jelly = module;
      schedule();
    }
  });
  return {
    refresh() { queueMicrotask(() => { for (const field of fields.values()) field.sync(); }); },
    dispose() {
      events.abort();
      observer.disconnect();
      settings.disconnect();
      cancelAnimationFrame(refreshFrame);
      cancelAnimationFrame(toggleFrame);
      cancelAnimationFrame(pickerFrame);
      sectionMotion?.cancel();
      selectionMotion?.cancel();
      for (const field of fields.values()) field.dispose();
      fields.clear();
    },
  };
}
