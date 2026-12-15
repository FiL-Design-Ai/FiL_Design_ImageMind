import { ref, watchEffect } from "vue";
import { usePanelText } from "@/composables/usePanelText";
import { inputConnected } from "@/nodes2/graphAccess";
import { api } from "/scripts/api.js";
import { app } from "/scripts/app.js";
import { evaluatePromptSource, resolvePromptSource } from "./prompt-director-source.js";
import { ease, motionOn } from "./preview-select.js";

const profile = {
  names: ["instruction", "source_prompt", "seed"],
  selector: '.lg-node[data-node-type="FiLPromptDirector"]',
  rowAttribute: "data-fil-pd-docked",
  centerProperty: "--fil-pd-port-center",
  findField(host, name) {
    if (name === "instruction") return host.querySelector(".fil-pd-instruction-row textarea");
    if (name === "source_prompt") return host.querySelector(".fil-pd-grow textarea");
    const seedRow = host.querySelector(".fil-pd-root > .fil-w-numfield");
    return seedRow?.getClientRects().length ? seedRow : host.querySelector("[data-fil-pd-settings]");
  },
  findRow(view, node, index) {
    return view.querySelector(`[data-slot-key="${CSS.escape(`${node.id}-in-${index}`)}"]`)?.closest(".lg-slot");
  },
};

// Nodes 2.0 positions sockets in the DOM even with the original panel.
// Keep the renderer bridge independent of the optional skin and Read UI.
export function attachDirectorPorts(node, host, canvas) {
  let stopped = false;
  let dispose;
  void import("../dataset/dataset-docked-inputs.js").then(({ attachPrototypeDockedInputs }) => {
    if (!stopped) dispose = attachPrototypeDockedInputs(node, host, canvas, profile);
  }).catch(error => console.warn("Prompt Director socket layout unavailable", error));
  return () => { stopped = true; dispose?.(); };
}

export function isPromptDirectorDockedInput(node, name) {
  return node.type === "FiLPromptDirector" && profile.names.includes(name);
}

function element(tag, className, value) {
  const el = document.createElement(tag);
  el.className = className;
  if (value) el.textContent = value;
  if (tag === "button") el.type = "button";
  return el;
}

const readerMessages = new Map([
  ["Reading connected source…", "Читаю подключённый источник…"],
  ["Open this subgraph from its node on the parent graph to select the connected source.", "Открой подграф из родительского узла, чтобы выбрать подключённый источник."],
  ["This subgraph input has no source on the parent graph.", "У этого входа подграфа нет источника в родительском графе."],
  ["Connected source", "Подключённый источник"],
  ["The connected source is empty.", "Подключённый источник пуст."],
  ["The connected source is unavailable. Check that the source node is enabled.", "Источник недоступен. Проверь, включён ли его узел."],
  ["This source produces text when it runs. Running it can also run upstream nodes or use their providers.", "Текст появится после запуска источника. При запуске могут выполниться предыдущие узлы и запросы к их провайдерам."],
  ["Waiting for the connected source…", "Ожидаю подключённый источник…"],
  ["This subgraph source has changed. Reopen Read to try again.", "Источник подграфа изменился. Открой окно чтения ещё раз."],
  ["The connected source is unavailable.", "Подключённый источник недоступен."],
  ["The source has not finished yet. Check the ComfyUI queue.", "Источник ещё выполняется. Проверь очередь ComfyUI."],
  ["ComfyUI could not read the connected source.", "ComfyUI не смог прочитать подключённый источник."],
  ["ComfyUI could not queue this source. Check the upstream inputs and try again.", "ComfyUI не смог поставить источник в очередь. Проверь входы предыдущих узлов и повтори."],
  ["ComfyUI did not return a job for this source.", "ComfyUI не вернул задание для этого источника."],
  ["ComfyUI could not retrieve the source result.", "Не удалось получить результат источника из ComfyUI."],
  ["This run did not return any text. Check the source in the ComfyUI queue.", "Запуск не вернул текста. Проверь источник в очереди ComfyUI."],
]);
const seedModesRu = { fixed: "Фиксированный", randomize: "Случайный", increment: "Увеличивать", decrement: "Уменьшать" };

function createReader(readContext, trigger) {
  const tr = usePanelText();
  const request = new AbortController();
  const { signal } = request;
  const dialog = element("dialog", "fil-pd-reader");
  const head = element("div", "fil-pd-reader-head");
  const close = element("button", "fil-pd-action");
  const title = element("strong", "fil-pd-reader-title");
  head.append(title, close);
  const note = element("p", "fil-pd-reader-note");
  note.setAttribute("role", "status");
  const resolve = element("button", "fil-pd-action fil-pd-resolve");
  const text = element("textarea", "fil-pd-reader-text");
  text.readOnly = true;
  text.spellcheck = false;
  dialog.append(head, note, resolve, text);
  let disposed = false;
  const status = ref("");
  const stopLanguage = watchEffect(() => {
    dialog.setAttribute("aria-label", tr("Source Prompt reader", "Чтение исходного промпта"));
    close.textContent = tr("Close", "Закрыть");
    title.textContent = tr("Source Prompt", "Исходный промпт");
    resolve.textContent = tr("Run source", "Запустить источник");
    text.setAttribute("aria-label", tr("Full Source Prompt", "Полный исходный промпт"));
    note.textContent = tr(status.value, readerMessages.get(status.value) ?? status.value);
    note.hidden = !status.value;
  });
  signal.addEventListener("abort", stopLanguage, { once: true });

  async function dismiss() {
    if (!dialog.open || dialog.hasAttribute("data-closing")) return;
    dialog.dataset.closing = "";
    request.abort();
    // Keep the native modal and its focus trap active through the exit.
    await Promise.allSettled(dialog.getAnimations().map(animation => animation.finished));
    if (dialog.open) dialog.close();
  }

  function onEscape(event) {
    if (event.key !== "Escape" || event.isComposing || !dialog.open) return;
    event.preventDefault();
    event.stopPropagation();
    void dismiss();
  }

  close.addEventListener("click", () => void dismiss());
  dialog.addEventListener("cancel", event => {
    event.preventDefault();
    void dismiss();
  });
  dialog.addEventListener("close", () => {
    request.abort();
    window.removeEventListener("keydown", onEscape, true);
    dialog.remove();
    if (!disposed) trigger.focus({ preventScroll: true });
  });
  dialog.addEventListener("wheel", event => event.stopPropagation(), { passive: true });

  function display(value, message) {
    status.value = message;
    text.hidden = typeof value !== "string";
    if (text.hidden) return;
    text.value = value;
    text.focus({ preventScroll: true });
    text.setSelectionRange(0, 0);
    text.scrollTop = 0;
  }

  return {
    async show(source, node, linked) {
      resolve.hidden = true;
      text.value = linked ? "" : source;
      status.value = linked ? "Reading connected source…" : "";
      document.body.append(dialog);
      dialog.showModal();
      window.addEventListener("keydown", onEscape, true);
      if (!linked) {
        display(source, "");
        return;
      }

      try {
        const context = readContext(node);
        if (!context) {
          display(null, "Open this subgraph from its node on the parent graph to select the connected source.");
          return;
        }
        if (context.unbound) {
          display(null, "This subgraph input has no source on the parent graph.");
          return;
        }
        const { root, executionId } = context;
        const { output } = await app.graphToPrompt(root);
        if (signal.aborted) return;
        const { text: value, link } = resolvePromptSource(output, executionId);
        if (typeof value === "string") {
          display(value, value ? "Connected source" : "The connected source is empty.");
          return;
        }
        if (!link) {
          display(null, "The connected source is unavailable. Check that the source node is enabled.");
          return;
        }
        display(null, "This source produces text when it runs. Running it can also run upstream nodes or use their providers.");
        resolve.hidden = false;
        resolve.addEventListener("click", async () => {
          resolve.disabled = true;
          display(null, "Waiting for the connected source…");
          try {
            const active = readContext(node);
            if (active?.executionId !== executionId || active.root !== root) throw new Error("This subgraph source has changed. Reopen Read to try again.");
            const { output: current } = await app.graphToPrompt(root);
            signal.throwIfAborted();
            const selected = resolvePromptSource(current, executionId);
            if (typeof selected.text !== "string" && !selected.link) throw new Error("The connected source is unavailable.");
            const result = selected.text ?? await evaluatePromptSource(api, current, selected.link, signal);
            if (!signal.aborted) {
              resolve.hidden = true;
              display(result, result ? "Connected source" : "The connected source is empty.");
            }
          } catch (error) {
            if (!signal.aborted) {
              const message = error.name === "TimeoutError" ? "The source has not finished yet. Check the ComfyUI queue." : error.message;
              display(null, message);
            }
          } finally {
            resolve.disabled = false;
          }
        }, { signal });
      } catch {
        if (!signal.aborted) display(null, "ComfyUI could not read the connected source.");
      }
    },
    dispose() {
      disposed = true;
      request.abort();
      window.removeEventListener("keydown", onEscape, true);
      if (dialog.open) dialog.close();
      dialog.remove();
    },
  };
}

export function attachPromptDirectorPreview(host, node, controller, canvas, readContext) {
  const tr = usePanelText();
  const events = new AbortController();
  const { signal } = events;
  const state = controller.state.nodeState;
  const instructionLabel = element("div", "fil-pd-preview-label", "Instruction");
  const sourceHeader = element("div", "fil-pd-preview-label");
  const sourceLabel = element("span", "", "Source Prompt");
  const read = element("button", "fil-pd-action", "Read");
  read.setAttribute("aria-label", "Read Source Prompt");
  read.setAttribute("aria-haspopup", "dialog");
  sourceHeader.append(sourceLabel, read);
  const settings = element("button", "fil-pd-preview-settings");
  settings.dataset.filPdSettings = "";
  settings.setAttribute("aria-label", "Additional settings");
  const caption = element("span", "fil-pd-settings-label", "Additional settings");
  const summary = element("span", "fil-pd-settings-summary");
  settings.append(caption, summary);

  let open = false;
  let frame;
  let compactFrame;
  let settingsMotion;
  let root;
  let instruction;
  let source;
  let reader;
  let needsHydration = true;
  host.dataset.filPdPreview = "";
  const sourceLinked = () => inputConnected(node, "source_prompt");

  function fitClassic() {
    if (compactFrame !== undefined) return;
    compactFrame = requestAnimationFrame(() => {
      compactFrame = undefined;
      if (host.hasAttribute("data-fil-classic-panel") || globalThis.LiteGraph?.vueNodesMode || node.flags?.collapsed || !node.graph || !host.offsetHeight) return;
      const height = Math.max(node.minSize?.[1] ?? 0, node.computeSize()[1]);
      if (Math.abs(node.size[1] - height) < 2) return;
      node.setSize([node.size[0], height]);
      canvas.setDirty(true, true);
    });
  }

  function refresh() {
    frame = undefined;
    root = host.querySelector(".fil-pd-root");
    const instructionRow = root?.querySelector(".fil-pd-instruction-row");
    const sourceRow = root?.querySelector(".fil-pd-grow");
    instruction = instructionRow?.querySelector("textarea");
    source = sourceRow?.querySelector("textarea");
    if (!instruction || !source) return;
    instruction.setAttribute("aria-label", tr("Instruction", "Инструкция"));
    source.setAttribute("aria-label", tr("Source Prompt", "Исходный промпт"));
    if (instructionLabel.nextElementSibling !== instructionRow) instructionRow.before(instructionLabel);
    if (sourceHeader.nextElementSibling !== sourceRow) sourceRow.before(sourceHeader);
    if (settings.previousElementSibling !== sourceRow) sourceRow.after(settings);
    if (needsHydration) {
      needsHydration = false;
      // The stock configure hook may restore the raw state after Vue mounted.
      // Re-notify that same reactive mirror without replacing it or changing its values.
      for (const [name, value] of Object.entries(state)) {
        delete state[name];
        state[name] = value;
      }
      queueMicrotask(update);
    }
    update();
    fitClassic();
  }

  function update() {
    settings.setAttribute("aria-expanded", String(open));
    const mode = String(state.mode).toLowerCase().includes("video") ? tr("Video", "Видео") : tr("Image", "Фото");
    const language = String(state.language || "en").toUpperCase();
    const modeKey = String(state.control_after_generate || "fixed");
    const modeLabel = modeKey.replace(/^./, c => c.toUpperCase());
    const seedMode = tr(modeLabel, Object.hasOwn(seedModesRu, modeKey) ? seedModesRu[modeKey] : modeLabel);
    const value = `${mode} · ${language} · ${seedMode}`;
    if (summary.textContent !== value) summary.textContent = value;
    read.disabled = !sourceLinked() && !source?.value.trim();
  }

  settings.addEventListener("click", () => {
    const heightBefore = root?.offsetHeight;
    settingsMotion?.cancel();
    delete settings.dataset.closing;
    open = !open;
    update();
    const heightAfter = root?.offsetHeight;
    if (motionOn() && heightBefore && heightAfter && heightBefore !== heightAfter) {
      if (!open) settings.dataset.closing = "";
      const animation = settingsMotion = root.animate(
        [{ height: `${heightBefore}px`, overflow: "clip" }, { height: `${heightAfter}px`, overflow: "clip" }],
        { duration: 205, easing: ease },
      );
      void animation.finished.then(() => {
        if (settingsMotion !== animation) return;
        delete settings.dataset.closing;
        host.filResize?.remeasure?.();
      }, () => {});
    }
    fitClassic();
  }, { signal });
  read.addEventListener("click", () => {
    const linked = sourceLinked();
    if (!linked && !source?.value.trim()) return;
    reader?.dispose();
    reader = createReader(readContext, read);
    void reader.show(source?.value ?? "", node, linked);
  }, { signal });

  function schedule() {
    if (frame === undefined) frame = requestAnimationFrame(refresh);
  }
  const stopLanguage = watchEffect(() => {
    instructionLabel.textContent = tr("Instruction", "Инструкция");
    sourceLabel.textContent = tr("Source Prompt", "Исходный промпт");
    read.textContent = tr("Read", "Читать");
    read.setAttribute("aria-label", tr("Read Source Prompt", "Читать исходный промпт"));
    const settingsLabel = tr("Additional settings", "Дополнительные настройки");
    settings.setAttribute("aria-label", settingsLabel);
    caption.textContent = settingsLabel;
    schedule();
  });
  const mutations = new MutationObserver(schedule);
  mutations.observe(host, { subtree: true, childList: true });
  const resize = new ResizeObserver(fitClassic);
  resize.observe(host);
  host.addEventListener("input", update, { signal });
  host.addEventListener("change", schedule, { signal });
  host.addEventListener("click", schedule, { capture: true, signal });
  const configure = node.onConfigure;
  const configurePreview = function (...args) {
    const result = configure?.apply(this, args);
    needsHydration = true;
    schedule();
    return result;
  };
  node.onConfigure = configurePreview;
  const connectionsChange = node.onConnectionsChange;
  const connectionsPreview = function (...args) {
    const result = connectionsChange?.apply(this, args);
    schedule();
    return result;
  };
  node.onConnectionsChange = connectionsPreview;
  schedule();

  const stopDock = attachDirectorPorts(node, host, canvas);

  return () => {
    events.abort();
    stopLanguage();
    mutations.disconnect();
    resize.disconnect();
    cancelAnimationFrame(frame);
    cancelAnimationFrame(compactFrame);
    settingsMotion?.cancel();
    if (node.onConfigure === configurePreview) node.onConfigure = configure;
    if (node.onConnectionsChange === connectionsPreview) node.onConnectionsChange = connectionsChange;
    stopDock?.();
    reader?.dispose();
    instructionLabel.remove();
    sourceHeader.remove();
    settings.remove();
    instruction?.removeAttribute("aria-label");
    source?.removeAttribute("aria-label");
    delete host.dataset.filPdPreview;
  };
}
