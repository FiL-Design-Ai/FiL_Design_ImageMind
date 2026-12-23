import type { LGraphNode } from "@/types/comfy";

export const PREFERENCES_KEY = "filModelCyclerPreferences";
export const THUMB_SIZES = [40, 54, 72, 96] as const;
export const ZOOM_SIZES = [256, 384, 512, 768] as const;
export const ZOOM_MODES = ["hover", "click", "off"] as const;

export interface CyclerPreferences {
  view: "cards" | "compact";
  showSize: boolean;
  showFolder: boolean;
  thumb: (typeof THUMB_SIZES)[number];
  zoom: (typeof ZOOM_MODES)[number];
  zoomSize: (typeof ZOOM_SIZES)[number];
}

const defaults: CyclerPreferences = {
  view: "cards",
  showSize: true,
  showFolder: true,
  thumb: 54,
  zoom: "hover",
  zoomSize: 512,
};

function option<T>(choices: readonly T[], value: unknown, fallback: T): T {
  return choices.find((choice) => choice === value) ?? fallback;
}

export function readCyclerPreferences(node?: LGraphNode): CyclerPreferences {
  const saved = node?.properties?.[PREFERENCES_KEY];
  if (!saved || typeof saved !== "object") return { ...defaults };
  const data = saved as Partial<CyclerPreferences>;
  return {
    view: option(["cards", "compact"], data.view, defaults.view),
    showSize: typeof data.showSize === "boolean" ? data.showSize : defaults.showSize,
    showFolder: typeof data.showFolder === "boolean" ? data.showFolder : defaults.showFolder,
    thumb: option(THUMB_SIZES, data.thumb, defaults.thumb),
    zoom: option(ZOOM_MODES, data.zoom, defaults.zoom),
    zoomSize: option(ZOOM_SIZES, data.zoomSize, defaults.zoomSize),
  };
}

export function thumbnailSize(view: CyclerPreferences["view"], size: number): number {
  return view === "compact" ? Math.round(size * 2 / 3) : size;
}
