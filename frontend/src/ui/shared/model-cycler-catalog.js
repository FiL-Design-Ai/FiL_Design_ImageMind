function modelKey(name) {
  return name.trim().replaceAll("\\", "/").toLowerCase();
}

function queueKeys(raw) {
  return new Set(raw.split("\n").map(line => modelKey(line.trim().replace(/^#\s*/, ""))).filter(Boolean));
}

export function attachModelCyclerCatalog(host, node, state) {
  const lifecycle = new AbortController();
  const { signal } = lifecycle;
  const addSelector = ".fil-band-add";
  let mountCatalog;
  let watchExit;
  let active;
  let clearMotion;
  let markedTrigger;

  function markTrigger() {
    const next = host.querySelector(addSelector);
    if (markedTrigger === next) return;
    if (active && active.trigger !== next) active.close();
    markedTrigger = next;
    if (next) {
      next.setAttribute("aria-haspopup", "dialog");
      next.setAttribute("aria-expanded", "false");
    }
  }

  let toolbarObserver;
  // The shared catalog is available when the LoRA prototype is loaded in the
  // isolated preview. Otherwise the normal Cycler toolbar can still be used.
  void Promise.all([
    import("../lora/lora-catalog.js"),
    import("../lora/picker-exit.js"),
  ]).then(([catalog, motion]) => {
    if (signal.aborted) return;
    mountCatalog = catalog.mountLoraCatalog;
    watchExit = motion.watchPickerExit;
    markTrigger();
    toolbarObserver = new MutationObserver(markTrigger);
    toolbarObserver.observe(host, { subtree: true, childList: true });
  }).catch(() => undefined);

  const mode = () => state.source_mode ?? "Diffusion Models";

  function open(trigger) {
    if (active?.trigger === trigger) {
      active.close(true);
      return;
    }
    active?.close();
    clearMotion?.();
    const sourceMode = mode();
    const source = sourceMode === "Diffusion Models" ? "diffusion_models" : "checkpoints";
    const session = new AbortController();
    const options = { signal: session.signal };
    const popup = document.createElement("div");
    popup.className = "fil-lora-popover fil-lora-catalog";
    popup.dataset.filUiCyclerCatalog = "";
    popup.setAttribute("role", "dialog");
    popup.setAttribute("aria-label", "Model Cycler catalog");

    const rect = trigger.getBoundingClientRect();
    const width = Math.min(innerWidth - 24, Math.max(rect.width, 410));
    const below = innerHeight - rect.bottom;
    const above = below < 300 && rect.top > below;
    popup.dataset.filLoraPicker = above ? "above" : "below";
    popup.style.left = `${Math.max(12, Math.min(rect.left, innerWidth - width - 12))}px`;
    popup.style.width = `${width}px`;
    popup.style[above ? "bottom" : "top"] = `${(above ? innerHeight - rect.top : rect.bottom) + 5}px`;
    popup.style.maxHeight = `${Math.max(100, (above ? rect.top : below) - 16)}px`;

    function close(refocus = false) {
      session.abort();
      trigger.setAttribute("aria-expanded", "false");
      popup.remove();
      if (active?.trigger === trigger) active = undefined;
      if (refocus && trigger.isConnected) trigger.focus({ preventScroll: true });
    }

    active = { trigger, close };
    trigger.setAttribute("aria-expanded", "true");
    const search = mountCatalog(popup, {
      signal: options.signal,
      source,
      pathKey: modelKey,
      existingPaths: () => queueKeys(String(state.model_list ?? "")),
      addModels(names) {
        if (mode() !== sourceMode) {
          close(true);
          return;
        }
        const raw = String(state.model_list ?? "");
        const current = raw.trim() === "#" ? "" : raw;
        const present = queueKeys(current);
        const fresh = names.filter(name => !present.has(modelKey(name)));
        if (fresh.length) {
          const separator = current && !current.endsWith("\n") ? "\n" : "";
          const graph = node.graph;
          graph?.beforeChange?.();
          try {
            // Write through the reactive controller so the queue, workflow and
            // hidden execution widget all see the same append.
            state.model_list = current + separator + fresh.join("\n");
          } finally {
            graph?.afterChange?.();
            graph?.setDirtyCanvas?.(true, true);
          }
        }
        close(true);
      },
    });

    document.body.append(popup);
    const stopMotion = watchExit(popup, () => {
      if (clearMotion === stopMotion) clearMotion = undefined;
    });
    clearMotion = stopMotion;
    search.focus({ preventScroll: true });

    const outside = event => !popup.contains(event.target) && !trigger.contains(event.target);
    document.addEventListener("pointerdown", event => {
      if (outside(event)) close();
    }, { ...options, capture: true });
    document.addEventListener("focusin", event => {
      if (outside(event)) close();
    }, options);
    popup.addEventListener("keydown", event => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      close(true);
    }, options);
    window.addEventListener("resize", () => close(), options);
    window.addEventListener("wheel", event => {
      if (!popup.contains(event.target)) close();
    }, { ...options, capture: true, passive: true });
  }

  host.addEventListener("click", event => {
    const add = event.target.closest(addSelector);
    if (!add || !mountCatalog) return;
    event.preventDefault();
    event.stopPropagation();
    open(add);
  }, { capture: true, signal });

  return () => {
    lifecycle.abort();
    toolbarObserver?.disconnect();
    active?.close();
    clearMotion?.();
    markedTrigger?.removeAttribute("aria-haspopup");
    markedTrigger?.removeAttribute("aria-expanded");
  };
}
