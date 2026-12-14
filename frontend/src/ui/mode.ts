import { activeThemeName, applyFilTheme } from "@/styles/brand";

let supported = new Set<string>();

export function configurePanels(ids: string[]) {
  supported = new Set(ids);
  document.documentElement.setAttribute("data-fil-modern", "");
  applyFilTheme(activeThemeName());
}

export function isModern(type: string): boolean {
  return supported.has(type);
}
