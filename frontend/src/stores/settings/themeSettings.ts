import { applyFilBaseTheme, applyFilTheme, detectComfyBase } from "@/styles/brand";
import { reapplyThemeToGraph } from "@/nodes2/nodeStyle";
import { renderAppearance } from "@/stores/settings/appearanceSettings";
/**
 * Re-checks ComfyUI's own light/dark mode and, when it flipped, re-themes.
 * Exported for the observer below and reused at startup.
 */
function syncBaseTheme(): void {
  applyFilBaseTheme(detectComfyBase());
  const app = (globalThis as unknown as { app?: unknown }).app;
  if (app) reapplyThemeToGraph(app);
}

/**
 * ComfyUI writes its palette as inline custom properties on `<html>` (there is
 * no class to hook — see `detectComfyBase`), so the only reliable signal that
 * the user switched palettes is that style attribute changing. Cheap: the
 * callback only re-renders when the computed base actually flipped, and palette
 * switches are a human-speed event.
 */
function watchComfyBaseTheme(): void {
  if (typeof MutationObserver === "undefined" || typeof document === "undefined") return;
  let last = detectComfyBase();
  new MutationObserver(() => {
    const now = detectComfyBase();
    if (now === last) return;
    last = now;
    syncBaseTheme();
  }).observe(document.documentElement, { attributes: true, attributeFilter: ["style", "class"] });
}

/** Applies the currently-saved theme at startup (onChange only fires on *future* changes, not the initial load). */
export function applyStartupTheme(_readSetting: <T>(id: string, fallback: T) => T): void {
  applyFilBaseTheme(detectComfyBase());
  applyFilTheme("default");
  // Same reason: the scope and animation settings publish themselves as
  // attributes on <html>, and their onChange only fires on later edits.
  renderAppearance();
  watchComfyBaseTheme();
}
