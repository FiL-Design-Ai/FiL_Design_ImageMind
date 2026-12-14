import { useI18n } from "./useI18n";

// Read the current language at render time, including in imperative panels.
export function usePanelText() {
  const { state } = useI18n();
  return (en: string, ru: string): string => state.lang === "ru" ? ru : en;
}

// Presentation only. Keep the canonical option value in the workflow.
const ruOptions: Record<string, string> = {
  "By Factor": "По коэффициенту",
  "Target Size": "По размеру",
  "Longest Edge": "По длинной стороне",
  "64 px (U-Net & DiT Safe)": "64 px (для U-Net и DiT)",
  "32 px (DiT Safe 4x4)": "32 px (для DiT 4×4)",
  "16 px (DiT Patch 2x2)": "16 px (патч DiT 2×2)",
  "8 px (1 Latent Pixel)": "8 px (1 пиксель латента)",
  "Disabled (Exact)": "Без привязки (точно)",
  "nearest": "До ближайшего",
  "up": "Вверх",
  "down": "Вниз",
  "Auto (256px)": "Авто (256 px)",
  "128px (Fast)": "128 px (быстро)",
  "256px (Opt)": "256 px (оптимально)",
  "384px (Smooth)": "384 px (плавно)",
  "Off": "Выкл",
  "Match": "Согласовать",
  "Luminance": "Яркость",
  "Wavelet": "Вейвлет",
  "Cosine (Smooth)": "Косинус (плавно)",
  "Smoothstep": "Плавный переход",
  "Linear": "Линейная",
  "fixed": "Фиксировать",
  "increment": "Увеличивать",
  "decrement": "Уменьшать",
  "randomize": "Случайный",
  "Increment (wrap)": "Увеличивать по кругу",
  "auto": "Авто",
  "latent": "Латент",
  "pixel": "Пиксели",
  "both": "Оба",
  "(none)": "(нет)",
  "same seed": "Тот же сид",
  "own": "Свой",
  "Offset (experimental)": "Смещение (экспериментально)",
  "UXO (experimental)": "UXO (экспериментально)",
  "Custom / None": "Свой / Нет",
  "Use reference (Style / General)": "Референс (стиль / общий)",
  "Krea2 Identity (High likeness)": "Krea2 (высокое сходство)",
  "Full Auto": "Полный автомат",
  "Gray World": "Серый мир",
  "Auto": "Авто",
  "None": "Нет",
  "true": "Да",
  "true (tiled)": "Да (тайлами)",
  "false": "Нет",
  "none": "Нет",
  "Manual": "Вручную",
  "Automatic": "Автоматически",
  "Random": "Случайный",
  "Disabled": "Отключено",
  "Enabled": "Включено",
  "(no models)": "(нет моделей)",
  "Fixed": "Фиксировать",
  "Increment": "Увеличивать",
  "Decrement": "Уменьшать",
  "Randomize": "Случайный"
};

export function useOptionText() {
  const tr = usePanelText();
  return (label: string): string => {
    const key = label.replace(/^[^\p{L}0-9(]+/u, "");
    if (!Object.hasOwn(ruOptions, key)) return label;
    return tr(label, label.slice(0, label.length - key.length) + ruOptions[key]);
  };
}
