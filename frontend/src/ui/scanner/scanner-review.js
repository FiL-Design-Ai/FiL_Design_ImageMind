import { framePaint } from "../shared/frame-colors.js";
import { activeThemeName } from "@/styles/brand";
import { panelTheme } from "@/styles/panelTheme";
import { app } from "/scripts/app.js";
import { api } from "/scripts/api.js";
import { watchEffect } from "vue";
import { useI18n } from "@/composables/useI18n";
import { createEvidenceMotion, reviewMotionEnabled } from "./review-motion.js";
import { attachReviewSockets } from "./review-sockets.js";
import { attachReviewPopoverEscape, attachReviewSeed } from "./review-seed.js";
import { createReviewLayout } from "./review-layout.js";

const ROUTE = "/fil_design_imagemind/scanner/review";
const SETTINGS = [
  "agent", "agent_focus", "detail_level", "language", "model_type", "response_format",
  "photo_style", "nsfw_photo_style", "art_style", "nsfw_art_style",
  "prompt", "negative_prompt", "custom_style", "creative_freedom", "seed",
];
const instances = new WeakMap();
let panelId = 0;

const TITLES = {
  subject: ["Subject", "Объект"],
  framing: ["Framing", "Кадрирование"],
  crop: ["Framing", "Кадрирование"],
  composition: ["Composition", "Композиция"],
  pose: ["Pose", "Поза"],
  hand: ["Hand", "Кисть"],
  hair: ["Hair", "Волосы"],
  metallic_arms: ["Metallic arms", "Металлические руки"],
  astronaut: ["Astronaut", "Астронавт"],
  spacesuit: ["Spacesuit", "Скафандр"],
  flight_suit: ["Flight suit", "Скафандр"],
  helmet: ["Helmet", "Шлем"],
  space_shuttle: ["Space shuttle", "Шаттл"],
  shuttle_model: ["Shuttle model", "Макет шаттла"],
  american_flag: ["American flag", "Флаг"],
  flag: ["Flag", "Флаг"],
  background_color: ["Background", "Фон"],
  lighting: ["Lighting", "Свет"],
};

function make(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value) element.textContent = value;
  return element;
}

function control(tag, className, value, type = "button") {
  const element = make(tag, className, value);
  element.type = type;
  return element;
}

function observationKey(field) {
  return ["frame+subject", "framing+subject"].includes(field) ? "subject" : field;
}

function sourceUrl(reference) {
  if (!reference?.filename || !["input", "temp"].includes(reference.type)) return "";
  const query = new URLSearchParams({
    filename: reference.filename,
    type: reference.type,
    subfolder: reference.subfolder ?? "",
  });
  return api.apiURL("/view?" + query);
}

function connectedImage(node) {
  const index = node.inputs?.findIndex(slot => slot.name === "image") ?? -1;
  const source = index < 0 ? null : node.getInputNode(index);
  if (source?.type !== "LoadImage") return "";
  const name = source.widgets?.find(widget => widget.name === "image")?.value;
  return typeof name === "string" ? name : "";
}

async function digest(bytes) {
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, "0")).join("");
}

// Match scanner_scene_runtime.image_identity for LoadImage's RGB float tensor.
// A filename alone is not proof: the user may have replaced the file in place.
async function restoreImage(name, expected, signal) {
  const url = sourceUrl({ type: "input", filename: name });
  const response = await fetch(url, { signal, cache: "no-store" });
  if (!response.ok) return null;
  const blob = await response.blob();
  const bitmap = await createImageBitmap(blob, { colorSpaceConversion: "none" });
  try {
    const { width, height } = bitmap;
    if (width * height > 12000000) return null;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(bitmap, 0, 0);
    const pixels = ctx.getImageData(0, 0, width, height).data;
    const rgb = new Float32Array(width * height * 3);
    for (let i = 0, j = 0; i < pixels.length; i += 4) {
      rgb[j++] = pixels[i] / 255;
      rgb[j++] = pixels[i + 1] / 255;
      rgb[j++] = pixels[i + 2] / 255;
    }
    const identity = `[[1, ${height}, ${width}, 3], "torch.float32", "${await digest(rgb)}"]`;
    return await digest(new TextEncoder().encode(identity)) === expected ? blob : null;
  } finally {
    bitmap.close();
  }
}

function attachReview(node, { host, state }) {
  const { t, state: locale } = useI18n();
  const local = (key, en, ru) => t("scn_review_" + key, locale.lang === "ru" ? ru : en);
  const frameCaption = () => local("frame", "Scene Map frame", "Кадр Scene Map");
  function fieldLabel(key) {
    const part = key.split(".");
    const id = ["elements", "details"].includes(part[0]) ? part[1] : key;
    const labels = Object.hasOwn(TITLES, id) ? TITLES[id] : undefined;
    return labels ? local("field_" + id, ...labels) : id.replaceAll("_", " ");
  }
  const detachSockets = attachReviewSockets(node, host, app.canvas);
  const id = "fil-optic-review-" + ++panelId;
  const panelLayout = createReviewLayout(host, state, id);
  const launch = control("button", "fil-review-launch");
  launch.setAttribute("aria-haspopup", "dialog");
  launch.setAttribute("aria-expanded", "false");
  launch.setAttribute("aria-controls", id);

  const dialog = make("section", "fil-review-dialog");
  dialog.id = id;
  dialog.setAttribute("popover", "auto");
  dialog.setAttribute("role", "dialog");
  dialog.setAttribute("aria-labelledby", id + "-title");

  const header = make("header", "fil-review-header");
  const heading = make("h2");
  heading.id = id + "-title";
  heading.tabIndex = -1;
  const transitions = make("div", "fil-review-transitions");
  transitions.setAttribute("role", "group");
  const slide = control("button");
  const fade = control("button");
  transitions.append(slide, fade);
  let transition = "slide";
  slide.setAttribute("aria-pressed", "true");
  fade.setAttribute("aria-pressed", "false");
  for (const [mode, button] of [["slide", slide], ["fade", fade]]) {
    button.addEventListener("click", () => {
      transition = mode;
      slide.setAttribute("aria-pressed", String(mode === "slide"));
      fade.setAttribute("aria-pressed", String(mode === "fade"));
    });
  }
  const close = control("button", "fil-review-close", "×");
  header.append(heading, transitions, close);

  const layout = make("div", "fil-review-grid");
  const visual = make("figure", "fil-review-figure");
  const caption = make("figcaption");
  const stage = make("div", "fil-review-stage");
  const photo = make("img", "fil-review-photo");
  const box = make("div", "fil-review-box");
  box.hidden = true;
  box.setAttribute("aria-hidden", "true");
  const boxLabel = make("span", "fil-review-location");
  boxLabel.hidden = true;
  boxLabel.setAttribute("aria-hidden", "true");
  const hotspots = make("div", "fil-review-hotspots");
  const missing = make("p", "fil-review-missing");
  stage.append(photo, box, boxLabel, hotspots);
  visual.append(caption, stage, missing);

  const text = make("div", "fil-review-text");
  const textHeader = make("div", "fil-review-text-head");
  const promptTitle = make("h3");
  const copy = control("button", "fil-review-copy");
  copy.disabled = true;
  textHeader.append(promptTitle, copy);
  const prompt = make("p", "fil-review-prompt");
  const editor = make("form", "fil-review-editor");
  editor.hidden = true;
  const title = make("h3");
  const previous = make("p", "fil-review-previous");
  previous.hidden = true;
  const label = make("label");
  const observationLabel = document.createTextNode("");
  const observation = make("textarea");
  observation.rows = 3;
  observation.maxLength = 1800;
  observation.required = true;
  label.append(observationLabel, observation);
  const actions = make("div", "fil-review-actions");
  const apply = control("button", "fil-review-apply", "", "submit");
  const undo = control("button", "fil-review-copy");
  undo.hidden = true;
  actions.append(apply, undo);
  editor.append(title, previous, label, actions);
  const status = make("p", "fil-review-status");
  status.setAttribute("role", "status");
  text.append(textHeader, prompt, editor, status);
  layout.append(visual, text);
  const evidenceMotion = createEvidenceMotion({ box, label: boxLabel });
  dialog.append(header, layout);
  document.body.append(dialog);

  let result;
  let active;
  let frame;
  let restoredUrl;
  function releaseImage() {
    if (restoredUrl) URL.revokeObjectURL(restoredUrl);
    restoredUrl = undefined;
  }
  let priorEdit;
  let pending;
  let automaticRegions = 0;
  let frameMismatch = false;
  let currentNote = "";
  let chips = [];
  let dots = [];
  const drafts = new Map();

  function refreshFrameLabels() {
    caption.textContent = frameCaption() + (automaticRegions
      ? " · " + local("auto_regions", "auto regions", "автообласти") + " " + automaticRegions : "");
    missing.textContent = frameMismatch
      ? local("frame_mismatch", "The frame could not be matched to the map. Check the image or select Read again.",
        "Не удалось подтвердить совпадение кадра с картой. Проверь изображение и при необходимости нажми Read again.")
      : local("missing_frame", "Run the node with an image to show the frame.", "Кадр появится после запуска узла с изображением.");
  }

  const stopLabels = watchEffect(() => {
    launch.textContent = local("open", "Review prompt ↗", "Проверить промпт ↗");
    heading.textContent = local("heading", "Prompt review", "Проверка промпта");
    transitions.setAttribute("aria-label", local("transition", "Outline transition", "Переход рамки"));
    slide.textContent = local("slide", "Slide", "Перемещение");
    fade.textContent = local("fade", "Fade", "Проявление");
    close.setAttribute("aria-label", local("close", "Close prompt review", "Закрыть проверку"));
    photo.alt = local("frame_alt", "Original frame from the saved Scene Map", "Исходный кадр сохранённой Scene Map");
    promptTitle.textContent = local("prompt", "Prompt", "Промпт");
    copy.textContent = local("copy", "Copy", "Копировать");
    observationLabel.data = local("observation", "Observation in this frame", "Наблюдение по кадру");
    apply.textContent = local("apply", "Update phrase", "Обновить фразу");
    undo.textContent = local("undo", "Restore original", "Вернуть исходную");
    refreshFrameLabels();
    if (active && !editor.hidden) {
      title.textContent = fieldLabel(active);
      if (!boxLabel.hidden) boxLabel.textContent = fieldLabel(active);
      if (priorEdit?.key === active) previous.textContent = local("previous", "Before: ", "Было: ") + priorEdit.text;
    }
    for (const [part, button] of chips) button.title = fieldLabel(part);
    for (const [part, button] of dots) button.setAttribute("aria-label", fieldLabel(part));
    refreshNote();
  });

  function refreshNote() {
    status.textContent = typeof currentNote === "function" ? currentNote() : currentNote;
  }

  function note(message, error = false) {
    currentNote = message;
    refreshNote();
    status.dataset.error = String(error);
  }

  function snapshot() {
    const linked = [...SETTINGS, "scene_map", "scene_map_enabled", "width", "height"].some(name => {
      const index = node.inputs?.findIndex(input => input.name === name) ?? -1;
      return index >= 0 && node.isInputConnected(index);
    });
    if (linked) throw new Error(local("linked_settings", "Prompt review requires settings entered in the node. IMAGE may be connected.",
      "Проверка доступна для настроек, заданных в самом узле. IMAGE можно подключать."));
    const source = state.nodeState;
    if (source.scene_map_enabled !== true || typeof source.scene_map !== "string" || !source.scene_map.trimStart().startsWith("{")) {
      throw new Error(local("no_map", "Run Optic Scanner with Scene Map enabled to create a saved map.",
        "Сначала запусти Scanner с включённой Scene Map, чтобы появилась сохранённая карта."));
    }
    const options = Object.fromEntries(SETTINGS.filter(key => source[key] !== undefined).map(key => [key, source[key]]));
    const nativeSeed = node.widgets?.find(widget => widget.name === "seed")?.value;
    if (Number.isSafeInteger(nativeSeed)) options.seed = nativeSeed;
    return { scene_map: source.scene_map, options };
  }

  function renderPicture() {
    const file = [frame, state.ui.opticReviewReference]
      .find(entry => entry?.image_sha256 && entry.image_sha256 === result.image_sha256);
    const src = restoredUrl || sourceUrl(file?.reference);
    if (src) {
      if (photo.getAttribute("src") !== src) photo.src = src;
    } else {
      photo.removeAttribute("src");
    }
    visual.dataset.hasFrame = String(Boolean(src));
    return Boolean(src);
  }

  function updateButtons() {
    apply.disabled = Boolean(pending) || !observation.value.trim()
      || observation.value.trim() === result?.fields[active]?.value;
    undo.disabled = Boolean(pending);
  }

  function select(key, { reveal = false, animate = false } = {}) {
    const field = result?.fields[key];
    if (!field) return;
    const changed = active !== key;
    active = key;
    editor.hidden = false;
    title.textContent = fieldLabel(key);
    observation.value = drafts.get(key) ?? field.value;
    for (const [part, button] of [...chips, ...dots]) button.setAttribute("aria-pressed", String(part === key));
    const region = visual.dataset.hasFrame === "true" ? field.box : null;
    if (changed || !animate) evidenceMotion.move(region, fieldLabel(key), animate ? transition : null);
    const showPrevious = priorEdit?.key === key;
    undo.hidden = previous.hidden = !showPrevious;
    if (showPrevious) previous.textContent = local("previous", "Before: ", "Было: ") + priorEdit.text;
    const match = reveal ? chips.find(([part]) => part === key)?.[1] : null;
    if (reveal && match) {
      prompt.scrollTop = Math.max(0, prompt.scrollTop + match.getBoundingClientRect().top - prompt.getBoundingClientRect().top - 12);
    }
    updateButtons();
  }

  function render(changedField) {
    const hasFrame = renderPicture();
    const parts = result.preview.scene_fragments.flat();
    chips = [];
    dots = [];
    const elements = [];
    let cursor = 0;

    // Keep the emitted prompt verbatim. Give a fragment a control only when
    // both its text and its editable source field are present.
    for (const part of parts) {
      const key = observationKey(part.field);
      if (!result.fields[key] || !part.text) continue;
      const start = result.prompt.indexOf(part.text, cursor);
      if (start === -1) continue;

      elements.push(document.createTextNode(result.prompt.slice(cursor, start)));
      const chip = control("button", "fil-review-chip", part.text);
      chip.title = fieldLabel(key);
      chip.dataset.region = String(Boolean(result.fields[key].box));
      chip.dataset.corrected = String(priorEdit?.key === key);
      chip.addEventListener("click", () => select(key, { animate: true }));
      chips.push([key, chip]);
      elements.push(chip);
      cursor = start + part.text.length;
    }
    elements.push(document.createTextNode(result.prompt.slice(cursor)));
    prompt.replaceChildren(...elements);
    copy.disabled = false;
    hotspots.replaceChildren();

    const placed = new Set();
    automaticRegions = 0;
    if (hasFrame) {
      const positions = JSON.parse(result.scene_map).positions ?? {};
      for (const [key] of chips) {
        const region = result.fields[key].box;
        const hash = region?.join(",");
        if (!hash || placed.has(hash)) continue;
        placed.add(hash);
        const id = /^(elements|details)\./.test(key) ? key.split(".")[1] : key;
        if (positions[id] && !positions[id].user_box) automaticRegions++;
        const [left, top, right, bottom] = region;
        const pin = control("button", "fil-review-hotspot");
        pin.setAttribute("aria-label", fieldLabel(key));
        pin.style.left = (left + right) / 20 + "%";
        pin.style.top = (top + bottom) / 20 + "%";
        pin.addEventListener("click", () => select(key, { reveal: true, animate: true }));
        hotspots.append(pin);
        dots.push([key, pin]);
      }
    }
    refreshFrameLabels();

    if (!chips.length) {
      editor.hidden = true;
      evidenceMotion.clear();
      note(() => local("no_fragments", "This format has no fragments that map directly to Scene Map fields.",
        "В этом формате нет фрагментов, которые можно напрямую сопоставить с полями Scene Map."));
      return;
    }

    const preferred = changedField || active || state.ui.opticReviewField;
    const selection = chips.find(([key]) => key === preferred)?.[0]
      ?? chips.find(([key]) => result.fields[key].box)?.[0] ?? chips[0][0];
    select(selection, { reveal: true });
    const updated = chips.find(([field]) => field === changedField)?.[1];
    if (updated && reviewMotionEnabled()) {
      updated.animate([
        { backgroundColor: "#a7edf2c9", color: "#102534" },
        { backgroundColor: "#8ddee650", color: "#efffff" },
      ], { duration: 680, easing: "ease-out" });
    }
  }

  async function compile(edit, revert = false) {
    pending?.abort();
    pending = undefined;
    let input;
    try {
      input = snapshot();
    } catch (error) {
      note(error.message, true);
      return;
    }

    const request = new AbortController();
    const old = result;
    pending = request;
    updateButtons();
    const compileFailure = () => local("compile_failed", "Could not build the prompt.", "Не удалось собрать промпт.");
    note(() => edit ? local("updating", "Updating the prompt…", "Пересобираю промпт…")
      : local("reading", "Reading the saved Scene Map…", "Читаю сохранённую Scene Map…"));
    try {
      const response = await api.fetchApi(ROUTE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...input, ...(edit ? { edit } : {}) }),
        signal: request.signal,
      });
      const reply = await response.json();
      if (!response.ok) throw new Error(reply.error ?? compileFailure());
      const name = connectedImage(node);
      let restored;
      if (name && reply.image_sha256 && frame?.image_sha256 !== reply.image_sha256) {
        restored = await restoreImage(name, reply.image_sha256, request.signal).catch(() => null);
      }
      if (request.signal.aborted) return;
      if (name !== connectedImage(node) || JSON.stringify(input) !== JSON.stringify(snapshot())) {
        throw new Error(local("changed_settings", "Settings changed. Reopen prompt review.", "Настройки изменились. Открой проверку ещё раз."));
      }
      releaseImage();
      if (restored) restoredUrl = URL.createObjectURL(restored);
      frameMismatch = restored === null;

      if (edit) {
        const chunk = old.preview.scene_fragments.flat().find(part => observationKey(part.field) === edit.field);
        priorEdit = revert ? undefined : {
          key: edit.field,
          value: old.fields[edit.field].value,
          text: chunk?.text ?? old.fields[edit.field].value,
        };
        drafts.delete(edit.field);
        state.nodeState.scene_map = reply.scene_map;
        panelLayout.refresh();
        state.ui.sceneMapPreview = reply.preview;
        node.graph?.change();
      }
      result = reply;
      const unchanged = edit && old.prompt === result.prompt;
      note(edit ? () => unchanged
        ? local("same_prompt", "Observation saved. The prompt stayed the same.", "Наблюдение сохранено. Выходной текст остался прежним.")
        : local("rebuilt", "Prompt rebuilt from the Scene Map.", "Промпт пересобран из Scene Map.") : "");
      render(edit && old.prompt !== result.prompt ? edit.field : undefined);
    } catch (error) {
      if (!request.signal.aborted) note(error.message || compileFailure, true);
    } finally {
      if (pending === request) {
        pending = undefined;
        updateButtons();
      }
    }
  }

  editor.addEventListener("submit", event => {
    event.preventDefault();
    if (!apply.disabled) compile({ field: active, value: observation.value.trim() });
  });
  observation.addEventListener("input", () => {
    drafts.set(active, observation.value);
    updateButtons();
  });
  undo.addEventListener("click", () => compile({ field: priorEdit.key, value: priorEdit.value }, true));
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(result.prompt);
      note(() => local("copied", "Prompt copied.", "Промпт скопирован."));
    } catch {
      note(() => local("copy_failed", "Could not copy the prompt automatically.", "Скопировать автоматически не удалось."), true);
    }
  });
  photo.addEventListener('load', () => {
    stage.style.setProperty('--review-ratio', String(photo.naturalWidth / photo.naturalHeight));
  });
  photo.addEventListener("error", () => {
    visual.dataset.hasFrame = "false";
    evidenceMotion.clear();
  });
  launch.addEventListener("click", () => {
    if (!dialog.matches(":popover-open")) dialog.showPopover({ source: launch });
  });
  close.addEventListener("click", () => {
    dialog.hidePopover();
    launch.focus({ preventScroll: true });
  });
  const detachEscape = attachReviewPopoverEscape(dialog, launch);
  dialog.addEventListener("toggle", ({ newState }) => {
    const opened = newState === "open";
    launch.setAttribute("aria-expanded", String(opened));
    if (opened) {
      result = undefined;
      automaticRegions = 0;
      frameMismatch = false;
      refreshFrameLabels();
      drafts.clear();
      prompt.textContent = "";
      editor.hidden = true;
      copy.disabled = true;
      visual.dataset.hasFrame = "false";
      evidenceMotion.clear();
      heading.focus({ preventScroll: true });
      compile();
    } else {
      pending?.abort();
      pending = undefined;
      releaseImage();
      evidenceMotion.clear();
    }
  });

  let seedRow;
  let detachSeed;
  const sectionEvents = new AbortController();
  const sectionAnimations = new Map();
  let sectionFrame;
  host.addEventListener("click", event => {
    const header = event.target.closest?.(".fil-w-section, summary");
    const section = header?.matches("summary")
      ? header.parentElement
      : header?.closest(".fil-section-block");
    if (!section?.closest(".fil-review-scanner") || !reviewMotionEnabled()) return;
    // Measure before Vue or the native summary changes visibility.
    const before = section.offsetHeight;
    sectionAnimations.get(section)?.cancel();
    cancelAnimationFrame(sectionFrame);
    sectionFrame = requestAnimationFrame(() => {
      if (!section.isConnected || !reviewMotionEnabled()) return;
      const after = section.offsetHeight;
      if (before === after) return;
      const animation = section.animate(
        [{ height: `${before}px`, overflow: "clip" }, { height: `${after}px`, overflow: "clip" }],
        { duration: 205, easing: "cubic-bezier(.22, 1, .36, 1)" },
      );
      sectionAnimations.set(section, animation);
      animation.onfinish = () => {
        if (sectionAnimations.get(section) !== animation) return;
        sectionAnimations.delete(section);
        // The temporary animated height can mask the expanded content during layout.
        host.filResize?.remeasure?.();
      };
    });
  }, { capture: true, signal: sectionEvents.signal });
  function mountLaunch() {
    const root = host.querySelector(".fil-scanner-root");
    if (!root) return;
    root.classList.add("fil-review-scanner");
    if (launch.parentElement !== root) root.append(launch);
    panelLayout.refresh();
    const row = root.querySelector(".fil-w-seedrow");
    if (row === seedRow) return;
    detachSeed?.();
    seedRow = row;
    detachSeed = attachReviewSeed(row, id);
  }
  const observer = new MutationObserver(mountLaunch);
  observer.observe(host, { subtree: true, childList: true, characterData: true });
  mountLaunch();

  return {
    onExecuted(output) {
      panelLayout.refresh();
      frame = output?.fil_optic_review_frame?.[0] ?? frame;
      if (dialog.matches(":popover-open")) compile();
    },
    dispose() {
      stopLabels();
      sectionEvents.abort();
      cancelAnimationFrame(sectionFrame);
      sectionAnimations.forEach(animation => animation.cancel());
      sectionAnimations.clear();
      detachEscape();
      detachSockets();
      detachSeed?.();
      panelLayout.dispose();
      releaseImage();
      pending?.abort();
      observer.disconnect();
      evidenceMotion.clear();
      dialog.remove();
    },
  };
}

export function install(nodeType) {
    const prototype = nodeType.prototype;
    const create = prototype.onNodeCreated;
    const configure = prototype.onConfigure;
    const executed = prototype.onExecuted;
    const remove = prototype.onRemoved;
    prototype.onDrawTitleBar = function (ctx, height, size) {
      ctx.save();
      ctx.fillStyle = panelTheme(activeThemeName()).header;
      ctx.beginPath();
      ctx.roundRect(0, -height, size[0], height, this.collapsed ? [8] : [8, 8, 0, 0]);
      ctx.fill();
      ctx.restore();
    };
    prototype.onNodeCreated = function (...args) {
      this._filSocketPolicy = "always";
      const result = create?.apply(this, args);
      Object.assign(this, framePaint());
      const controller = this._filVueApps?.fil_scanner_view;
      if (controller) instances.set(this, attachReview(this, controller));
      return result;
    };
    prototype.onConfigure = function (...args) {
      const result = configure?.apply(this, args);
      Object.assign(this, framePaint());
      return result;
    };
    prototype.onExecuted = function (...args) {
      const result = executed?.apply(this, args);
      instances.get(this)?.onExecuted(args[0]);
      return result;
    };
    prototype.onRemoved = function (...args) {
      instances.get(this)?.dispose();
      instances.delete(this);
      return remove?.apply(this, args);
    };
}
