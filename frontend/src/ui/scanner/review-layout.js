import { watch } from "vue";
import { useI18n } from "@/composables/useI18n";
import { usePanelText } from "@/composables/usePanelText";

const fields = [
  ["Prompt", "Промпт"],
  ["Negative prompt", "Негативный промпт"],
  ["Custom style", "Свой стиль"],
];
const russianRegions = new Intl.PluralRules("ru");
// The growable DOM host owns both the content minimum and the user's stretch.
export function createReviewLayout(host, state, id) {
  const tr = usePanelText();
  const { state: locale } = useI18n();
  host.setAttribute("data-fil-review-compact", "");
  let lastMap;
  let regionCount = 0;

  function summaryFor(map) {
    if (map === lastMap) return regionCount;
    lastMap = map;
    regionCount = 0;
    if (typeof map !== "string" || !map.trimStart().startsWith("{")) return regionCount;

    try {
      const { positions } = JSON.parse(map);
      regionCount = Object.values(positions ?? {}).filter(region => {
        const box = region?.user_box ?? region?.box;
        return Array.isArray(box) && box.length === 4;
      }).length;
    } catch { /* The native status presents maps that are not available. */ }
    return regionCount;
  }

  function labelInputs(root) {
    const editors = root.querySelectorAll(".fil-section-block .fil-w-textarea");
    if (editors.length !== fields.length) return;
    editors.forEach((field, index) => {
      const row = field.closest(".fil-w-row");
      if (!row) return;
      if (field.dataset.filReviewEditor) {
        const label = row.querySelector(".fil-review-field-label");
        const localized = tr(...fields[index]);
        if (label && label.textContent !== localized) label.textContent = localized;
        return;
      }
      field.id ||= `${id}-field-${index}`;
      field.dataset.filReviewEditor = index === 0 ? "prompt" : "short";
      field.rows = 1;
      // Custom style already has a visible label on its section toggle.
      if (index === 2) {
        const title = row.closest(".fil-section-block")?.querySelector(".fil-w-section-title");
        if (title) {
          title.id ||= `${id}-style-label`;
          field.setAttribute("aria-labelledby", title.id);
          return;
        }
      }

      const label = document.createElement("label");
      label.className = "fil-review-field-label";
      label.htmlFor = field.id;
      label.textContent = tr(...fields[index]);
      row.prepend(label);
    });
  }

  function stylePicker(root) {
    const row = root.querySelector(".fil-single-style-block");
    const picker = row?.querySelector(".fil-style-picker-btn");
    if (!picker) return;
    let label = row.querySelector(".fil-review-style-label");
    if (!label) {
      label = document.createElement("span");
      label.className = "fil-review-style-label";
      row.prepend(label);
    }
    const localized = tr("Style", "Стиль");
    if (label.textContent !== localized) label.textContent = localized;
    const text = picker.textContent.trim();
    const value = picker.classList.contains("has-styles") ? text : text.replace(/^.*?:\s*/, "");
    if (picker.dataset.filReviewStyle !== value) picker.dataset.filReviewStyle = value;
  }

  function mapStatus(root) {
    const bar = root.querySelector(".scene-map-bar");
    if (!bar) return;
    let status = bar.querySelector(".fil-review-map-saved");
    const count = summaryFor(state.nodeState.scene_map);
    const saved = root.querySelector(".scene-map-editor") && typeof lastMap === "string" && lastMap.trimStart().startsWith("{");
    if (!saved) {
      if (status) status.hidden = true;
      return;
    }
    if (!status) {
      status = document.createElement("span");
      status.className = "fil-review-map-saved";
      status.setAttribute("role", "status");
      bar.prepend(status);
    }
    const noun = { one: "область", few: "области", many: "областей" }[russianRegions.select(count)] ?? "области";
    const regions = tr(`${count} ${count === 1 ? "region" : "regions"}`, `${count} ${noun}`);
    const caption = tr("Map saved", "Карта сохранена") + (count ? " · " + regions : "");
    if (status.textContent !== caption) status.textContent = caption;
    status.hidden = false;
  }

  function refresh() {
    const root = host.querySelector(".fil-scanner-root");
    if (!root) return;
    for (const title of root.querySelectorAll(".fil-w-section-title")) {
      const current = title.textContent.trim();
      const plain = current.replace(/^[^\p{L}\p{N}]+/u, "");
      const styled = plain === plain.toUpperCase()
        ? plain.toLowerCase().replace(/\p{L}/u, first => first.toUpperCase()) : plain;
      if (styled && current !== styled) title.textContent = styled;
    }
    const format = root.querySelector(".fil-section-block:not(:has(.fil-w-section)) .fil-w-segmented-label");
    if (format?.lastChild?.nodeType === Node.TEXT_NODE) {
      const current = format.lastChild.textContent.trim();
      const plain = current.replace(/^[^\p{L}\p{N}]+/u, "");
      if (plain && plain !== current) format.lastChild.textContent = plain;
    }
    labelInputs(root);
    stylePicker(root);
    mapStatus(root);
  }

  host.addEventListener("change", refresh);
  host.addEventListener("pointerup", refresh);
  const stopLanguage = watch(() => locale.lang, refresh, { flush: "post" });
  return {
    refresh,
    dispose() {
      stopLanguage();
      host.removeEventListener("change", refresh);
      host.removeEventListener("pointerup", refresh);
    },
  };
}
