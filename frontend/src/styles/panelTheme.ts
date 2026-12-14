import type { FilThemeName } from "./brand";

// Keep the same geometry and dark ink on every saturated control.
// Columns are accent, canvas body, header, field, hover, divider and secondary text.
type Tones = [string, string, string, string, string, string, string];
const tones: Record<FilThemeName, Tones> = {
  default:        ["#a4fe1b", "#121212", "#191919", "#202020", "#2e2e2e", "#383838", "#ababab"],
  travelmate:     ["#b6d588", "#171a14", "#1e221a", "#252a20", "#303829", "#424b39", "#bcc5af"],
  neo_emerald:    ["#46edaa", "#0c1715", "#12211e", "#192c27", "#243c35", "#345249", "#a4c5ba"],
  hollywood_teal: ["#42dfda", "#0e1925", "#132232", "#1a2c3d", "#253d50", "#355267", "#abc2d4"],
  nft_vibe:       ["#bd9aff", "#161220", "#201a2d", "#292138", "#382e4c", "#504168", "#c5b7d9"],
  cyberpunk:      ["#86efea", "#10121e", "#1a1f32", "#101321", "#232541", "#34364f", "#b4bbd6"],
  cyberpunk_2077: ["#ffed29", "#131217", "#201a1e", "#201a21", "#39272f", "#69444b", "#90d8df"],
  cyber_punch:    ["#ffd000", "#121212", "#191919", "#202020", "#2e2e2e", "#383838", "#bdbdbd"],
  cyber_punch_hud:["#ff9947", "#191310", "#231b17", "#30241d", "#403127", "#594436", "#cfb9a7"],
  pixaroma:       ["#ff8569", "#171718", "#1e1f21", "#26282b", "#34373a", "#46494e", "#b9bbc0"],
  fallout:        ["#ffda54", "#193d62", "#f5c633", "#112b43", "#2c5374", "#4b6f91", "#e1e9e9"],
  robco:          ["#91ff9d", "#0a1f12", "#122d18", "#06190e", "#174326", "#406e42", "#a6e9a5"],
  pipboy:         ["#94ed8a", "#302d27", "#3a3123", "#0a1009", "#3c372a", "#83704f", "#e7d7ac"],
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
  "FiL Green": "travelmate",
  "Neo Emerald": "neo_emerald",
  "Hollywood Teal": "hollywood_teal",
  "NFT Vibe": "nft_vibe",
  Cyberpunk: "cyberpunk",
  Pixaroma: "pixaroma",
  "Cyber Punch HUD": "cyber_punch_hud",
  Fallout: "fallout",
  "Fallout RobCo": "robco",
  "Cyber Punch": "cyber_punch",
  "Cyberpunk 2077": "cyberpunk_2077",
  Pipboy: "pipboy",
};
