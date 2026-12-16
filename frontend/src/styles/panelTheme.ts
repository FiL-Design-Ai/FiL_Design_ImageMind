import type { FilThemeName } from "./brand";

// Keep the same geometry and dark ink on every saturated control.
// Columns are accent, canvas body, header, field, hover, divider and secondary text.
type Tones = [string, string, string, string, string, string, string];
const tones: Record<FilThemeName, Tones> = {
  default:        ["#a4fe1b", "#121212", "#191919", "#202020", "#2e2e2e", "#383838", "#ababab"],
};

export function panelTheme(name: FilThemeName) {
  const [accent, panel, header, panelAlt, hover, line, muted] = tones[name] ?? tones.default;
  return { accent, panel, header, panelAlt, hover, line, muted };
}

export function panelVars(name: FilThemeName): string {
  const p = panelTheme(name);
  return Object.entries(p).map(([key, value]) => `--fil-ui-${key}:${value};`).join("") +
    `--fil-ui-tint:color-mix(in srgb,${p.accent} 12%,${p.panelAlt});
     --fil-ui-edge:color-mix(in srgb,${p.accent} 48%,${p.panelAlt});
     --fil-ui-bright:color-mix(in srgb,${p.accent} 72%,white);
     --fil-border:${p.line};--fil-input-border:${p.line};--fil-inset:${p.header};
     --fil-surface-bg:${p.panel};--fil-surface-border:${p.line};--fil-surface-blur:0px;
     --fil-surface-shadow:none;--fil-surface-radius:6px;--fil-glass-bg:${p.panelAlt};
     --fil-glass-border:${p.line};--fil-pill-bg:${p.panelAlt};--fil-pill-border:${p.line};
     --fil-field-radius:6px;--fil-pill-radius:6px;--fil-accent-text:${p.accent};`;
}

export const THEME_VALUE_TO_NAME: Record<string, FilThemeName> = {
  Default: "default",
};
