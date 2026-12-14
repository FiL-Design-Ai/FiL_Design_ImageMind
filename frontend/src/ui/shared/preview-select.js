import { usePanelText } from "@/composables/usePanelText";
import { watch } from "vue";
const reduced = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)");
export const ease = "cubic-bezier(.22, 1, .36, 1)";
export const motionOn = () => !reduced?.matches && document.documentElement.dataset.filMotion !== "off";

export function attachSelects(host, signal) {
  let dismiss;

  function show(select) {
    dismiss?.(false, true);
    const options = [...select.options];
    if (!options.length) return;
    const events = new AbortController();
    const listener = { signal: events.signal };
    const tr = usePanelText();
    const popup = document.createElement("div");
    popup.className = "fil-ui-preview-picker";
    popup.setAttribute("role", "dialog");
    popup.setAttribute("aria-label", select.getAttribute("aria-label") || tr("Choose an option", "Выбери вариант"));
    const search = document.createElement("input");
    search.type = "search";
    search.placeholder = tr("Search options…", "Поиск вариантов…");
    search.setAttribute("aria-label", tr("Search options", "Поиск вариантов"));
    const list = document.createElement("div");
    list.className = "fil-ui-preview-options";
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", tr("Options", "Варианты"));
    popup.append(search, list);

    const rect = select.getBoundingClientRect();
    const width = Math.min(innerWidth - 24, Math.max(rect.width, 240));
    const below = innerHeight - rect.bottom;
    const above = below < 220 && rect.top > below;
    popup.style.left = `${Math.max(12, Math.min(rect.left, innerWidth - width - 12))}px`;
    popup.style.width = `${width}px`;
    popup.style[above ? "bottom" : "top"] = `${(above ? innerHeight - rect.top : rect.bottom) + 4}px`;
    popup.style.maxHeight = `${Math.min(360, Math.max(100, (above ? rect.top : below) - 16))}px`;
    const rise = above ? 6 : -6;
    let active = 0;
    let buttons = [];

    function close(refocus = false, immediate = false) {
      events.abort();
      if (refocus && select.isConnected) select.focus({ preventScroll: true });
      if (immediate || !motionOn()) {
        popup.remove();
        return;
      }
      const { opacity, translate } = getComputedStyle(popup);
      popup.setAttribute("aria-hidden", "true");
      popup.inert = true;
      popup.animate([{ opacity, translate }, { opacity: 0, translate: `0 ${rise}px` }],
        { duration: 170, easing: "ease-in-out", fill: "both" }).finished.then(
        () => popup.remove(), () => popup.remove(),
      );
    }
    dismiss = close;

    function choose(index) {
      if (!select.isConnected || select.disabled || !select.options[index] || select.options[index].disabled) {
        close();
        return;
      }
      select.selectedIndex = index;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      close(true);
    }

    function highlight(index) {
      if (!buttons.length) return;
      active = (index + buttons.length) % buttons.length;
      buttons.forEach((button, i) => button.toggleAttribute("data-active", i === active));
      buttons[active].scrollIntoView({ block: "nearest" });
    }

    function render() {
      const query = search.value.trim().toLowerCase();
      list.replaceChildren();
      buttons = [];
      options.forEach((option, index) => {
        if (!option.text.toLowerCase().includes(query)) return;
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = option.text;
        button.title = option.title;
        button.disabled = option.disabled || Boolean(option.closest("optgroup")?.disabled);
        button.setAttribute("role", "option");
        button.setAttribute("aria-selected", String(index === select.selectedIndex));
        button.tabIndex = -1;
        button.addEventListener("click", () => choose(index));
        list.append(button);
        if (!button.disabled) buttons.push(button);
      });
      if (!list.childElementCount) list.textContent = tr("No matching options", "Нет совпадений");
      highlight(Math.max(0, buttons.findIndex(button => button.getAttribute("aria-selected") === "true")));
    }

    search.addEventListener("input", render);
    popup.addEventListener("keydown", event => {
      if (!["ArrowUp", "ArrowDown", "Enter", "Escape", "Tab"].includes(event.key)) return;
      if (event.key === "Tab") { close(true, true); return; }
      event.preventDefault();
      event.stopPropagation();
      if (event.key === "Escape") close(true);
      else if (event.key === "Enter") buttons[active]?.click();
      else highlight(active + (event.key === "ArrowUp" ? -1 : 1));
    });
    document.addEventListener("pointerdown", event => {
      if (event.target !== select && !popup.contains(event.target)) close();
    }, { ...listener, capture: true });
    document.addEventListener("focusin", event => {
      if (event.target !== select && !popup.contains(event.target)) close();
    }, listener);
    window.addEventListener("resize", () => close(), listener);
    window.addEventListener("wheel", event => {
      if (!popup.contains(event.target)) close();
    }, { ...listener, capture: true, passive: true });
    document.body.append(popup);
    const stop = watch(() => tr("en", "ru"), () => {
      popup.setAttribute("aria-label", select.getAttribute("aria-label") || tr("Choose an option", "Выбери вариант"));
      search.placeholder = tr("Search options…", "Поиск вариантов…");
      search.setAttribute("aria-label", tr("Search options", "Поиск вариантов"));
      list.setAttribute("aria-label", tr("Options", "Варианты"));
      render();
    }, { flush: "post" });
    events.signal.addEventListener("abort", stop, { once: true });
    render();
    search.focus({ preventScroll: true });
    if (motionOn()) popup.animate([{ opacity: 0, translate: `0 ${rise}px` }, { opacity: 1, translate: "0 0" }],
      { duration: 210, easing: ease });
  }

  const intercept = (event) => {
    const select = event.target;
    if (!(select instanceof HTMLSelectElement) || !select.matches(".fil-w-select-input") || select.disabled
      || select.multiple || select.size > 1 || select.options.length < 2) return;
    event.preventDefault();
    event.stopPropagation();
    show(select);
  };
  host.addEventListener("mousedown", event => {
    if (event.button === 0) intercept(event);
  }, { capture: true, signal });
  host.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " " || (event.altKey && event.key === "ArrowDown")) intercept(event);
  }, { capture: true, signal });
  signal.addEventListener("abort", () => dismiss?.(false, true), { once: true });
}
