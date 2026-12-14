export function attachReviewPopoverEscape(popover, trigger) {
  const dismiss = event => {
    if (event.key !== "Escape" || event.isComposing || !popover.matches(":popover-open")) return;
    event.preventDefault();
    event.stopPropagation();
    popover.hidePopover();
    trigger.focus({ preventScroll: true });
  };
  window.addEventListener("keydown", dismiss, true);
  return () => window.removeEventListener("keydown", dismiss, true);
}

export function attachReviewSeed(row, id) {
  const field = row?.querySelector(".fil-w-seedrow-field");
  const actions = [...(row?.querySelectorAll(".fil-w-seedrow-pill") ?? [])];
  if (!field || actions.length !== 3) return;
  const tr = usePanelText();

  function button(text) {
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = text;
    element.addEventListener("pointerdown", event => event.stopPropagation());
    return element;
  }

  const label = document.createElement("span");
  label.className = "fil-review-seed-label";
  const minus = button("−");
  const plus = button("+");
  minus.dataset.delta = "-1";
  plus.dataset.delta = "1";
  const dice = button("");
  dice.className = "fil-new-fixed-seed";
  dice.addEventListener("click", () => actions[2].click());
  const mode = button("");
  mode.className = "fil-review-seed-mode";
  mode.setAttribute("aria-haspopup", "dialog");
  const icon = document.createElement("i");
  icon.setAttribute("aria-hidden", "true");
  mode.append(icon);

  const menu = document.createElement("div");
  menu.className = "fil-review-seed-menu";
  menu.id = `${id}-seed`;
  menu.popover = "auto";
  menu.setAttribute("role", "dialog");
  mode.popoverTargetElement = menu;
  const detachEscape = attachReviewPopoverEscape(menu, mode);

  actions.forEach(action => {
    const option = button("");
    option.addEventListener("click", () => {
      action.click();
      menu.hidePopover();
      mode.focus({ preventScroll: true });
    });
    menu.append(option);
  });
  menu.addEventListener("toggle", () => {
    const open = menu.matches(":popover-open");
    mode.setAttribute("aria-expanded", String(open));
    if (!open) return;
    const anchor = mode.getBoundingClientRect();
    const { offsetWidth: width, offsetHeight: height } = menu;
    const top = anchor.bottom + height + 4 <= window.innerHeight - 4
      ? anchor.bottom + 4 : anchor.top - height - 4;
    const left = Math.min(anchor.right - width, window.innerWidth - width - 4);
    menu.style.top = `${Math.max(4, top)}px`;
    menu.style.left = `${Math.max(4, left)}px`;
  });

  function sync() {
    actions.forEach((action, index) => {
      const option = menu.children[index];
      option.textContent = action.textContent.trim();
      option.title = action.title;
    });
    minus.disabled = plus.disabled = field.disabled || field.readOnly;
    dice.disabled = field.disabled || actions[2].disabled;
    mode.disabled = field.disabled;
    mode.title = field.title;
    mode.setAttribute("aria-label", `${tr("Seed", "Сид")} · ${field.title}`);
    icon.className = field.readOnly ? "icon-[lucide--shuffle]" : "icon-[lucide--pin]";
    menu.firstElementChild.toggleAttribute("data-selected", field.readOnly && !field.disabled);
  }

  function step(delta) {
    const next = Number(field.value) + delta;
    if (field.disabled || field.readOnly || !Number.isSafeInteger(next) || next < 0) return;
    field.value = String(next);
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }

  minus.addEventListener("click", () => step(-1));
  plus.addEventListener("click", () => step(1));
  const observer = new MutationObserver(sync);
  observer.observe(field, { attributes: true, attributeFilter: ["disabled", "readonly", "title"] });
  for (const action of actions) {
    observer.observe(action, { attributes: true, attributeFilter: ["title"], subtree: true, childList: true, characterData: true });
  }
  row.append(label, minus, plus, dice, mode, menu);
  row.setAttribute("data-fil-review-seed", "");
  mode.setAttribute("aria-expanded", "false");
  const stopLanguage = watchEffect(() => {
    label.textContent = tr("Seed", "Сид");
    dice.title = tr("New fixed random seed", "Новый случайный фиксированный сид");
    dice.setAttribute("aria-label", dice.title);
    minus.setAttribute("aria-label", tr("Decrease seed", "Уменьшить сид"));
    plus.setAttribute("aria-label", tr("Increase seed", "Увеличить сид"));
    menu.setAttribute("aria-label", tr("Seed", "Сид"));
    sync();
  }, { flush: "post" });

  return () => {
    stopLanguage();
    detachEscape();
    observer.disconnect();
    row.removeAttribute("data-fil-review-seed");
    for (const element of [label, minus, plus, dice, mode, menu]) element.remove();
  };
}
import { watchEffect } from "vue";
import { usePanelText } from "@/composables/usePanelText";
