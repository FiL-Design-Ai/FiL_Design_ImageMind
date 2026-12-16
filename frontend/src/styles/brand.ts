import { panelTheme, panelVars } from "./panelTheme";
/**
 * FiL_Design_ImageMind design-system tokens.
 * Mirrors the legacy web/core/ui.js FIL_PALETTE so existing CSS variables
 * (`--fil-accent`, `--fil-panel`, ...) keep the same meaning.
 */
import { vueNodeSkinCss } from "@/styles/vueNodeSkin";
/**
 * `accentInk` is the text color painted ON the accent (active segment, primary
 * button, active pill). It is deliberately dark in every theme: white on these
 * accents measures 1.5–2.5:1, far under the 4.5:1 WCAG AA floor for the 11–13px
 * labels that use it. Each value below is the theme's own darkest surface tone
 * pushed to ≥4.5:1 against its accent — see the per-theme comments.
 *
 * IMPORTANT — how the ratios below were measured. Not against `panel`/`panelAlt`:
 * a widget never sits on those directly. The node body is `--fil-surface-bg`
 * (a 6% tint) over the color LiteGraph paints on its canvas, and rows stack
 * `--fil-surface-1/2` on top of that, so the real backdrop is a good deal
 * lighter. Measuring against the nominal palette values overstates contrast by
 * roughly 0.5–1.0 and is how an earlier pass wrongly certified `muted` and
 * `danger` as compliant. The figures here come from reading composited
 * `getComputedStyle` values off a live graph — the segmented trough is the
 * worst case for `muted`, a plain row for `danger`.
 */
export const FIL_PALETTE = {
  accent: "#f08a45",
  accentInk: "#241206", // 7.24:1 on #f08a45 (white was 2.49:1)
  panel: "#171b22",
  panelAlt: "#222934",
  text: "#e8edf3",
  muted: "#a4afbb", // 4.65:1 in a segmented trough (#9ca8b5 read 4.29:1)
  danger: "#f17575", // 4.74:1 on a panel row (#ef6666 read 4.25:1)
  ok: "#62c987",
} as const;

export type FilPaletteKey = keyof typeof FIL_PALETTE;
export type FilPalette = Record<FilPaletteKey, string>;

/**
 * Palette for when ComfyUI itself is running a light color palette, detected by
 * `detectComfyBase()` and applied by `renderTheme()`. Every Vue widget reads
 * colors through `var(--fil-*)`, never a hardcoded hex, so redefining these
 * re-themes the whole extension without touching component CSS.
 *
 * Applies to the "default" theme only — the five named themes are deliberate
 * choices and keep their own colors on a light canvas.
 */
const FIL_PALETTE_LIGHT: FilPalette = {
  accent: "#c9682c",
  accentInk: "#1c1006", // 4.88:1 on #c9682c (white was 3.82:1)
  panel: "#eef1f5",
  panelAlt: "#e2e6ec",
  text: "#1c2430",
  muted: "#48505d", // 6.16:1 in a segmented trough (#5b6572 read 3.44:1)
  danger: "#a83737", // 4.73:1 on a panel row (#b13a3a read 4.37:1)
  ok: "#2a7046", // 4.78:1 on panelAlt; #3f8f5f sat at 3.16:1
};

export type FilThemeName = "default";
const THEMES = { default: FIL_PALETTE };
export const FIL_THEME_NAMES = Object.keys(THEMES) as FilThemeName[];

/**
 * Mutable "currently active" palette — updated in place (never reassigned)
 * by `applyFilTheme()`. `nodeStyle.ts` reads this instead of the frozen
 * `FIL_PALETTE` default when coloring a node's native LiteGraph title/body
 * at creation time, so newly dropped nodes always match whichever theme is
 * selected, not just Vue-rendered widget content (which re-themes for free
 * via CSS variables — no JS involved there).
 */
export const ACTIVE_PALETTE: FilPalette = { ...FIL_PALETTE };

let themeBaseEl: HTMLStyleElement | null = null;
let themeVarsEl: HTMLStyleElement | null = null;
let themeEffectsEl: HTMLStyleElement | null = null;
let vueSkinEl: HTMLStyleElement | null = null;

/**
 * The two axes that decide the palette, kept apart:
 *  - `currentTheme` — what the user picked in our own Theme setting.
 *  - `currentBase`  — whether ComfyUI itself is running light or dark.
 *
 * `FIL_PALETTE_LIGHT` only ever applies to the "default" theme. Picking
 * Cyberpunk means Cyberpunk on a light canvas too; that is an explicit choice,
 * not something to second-guess.
 */
let currentTheme: FilThemeName = "default";
let currentBase: FilBaseTheme = "dark";

/**
 * Which theme is live, by name.
 *
 * Callers that need to branch per theme MUST use this rather than comparing
 * `ACTIVE_PALETTE.accent` to a hex literal. Canvas drawing in
 * `nodes2/nodeStyle.ts` used to do the latter, which silently reverts a theme's
 * whole title-bar treatment to the default branch the moment its accent is
 * retuned — and accents do get retuned, because they are held to a contrast
 * ratio (see the ratios recorded beside each palette value above).
 */
export function activeThemeName(): FilThemeName {
  return currentTheme;
}

export type FilBaseTheme = "light" | "dark";

/**
 * Which palette wins right now. Kept in one place so `applyFilTheme` and
 * `applyFilBaseTheme` cannot drift apart.
 */
function resolvePalette(): FilPalette {
  if (currentTheme === "default" && currentBase === "light") return FIL_PALETTE_LIGHT;
  return THEMES[currentTheme] ?? FIL_PALETTE;
}

/**
 * `--fil-border` is emitted here, alongside the palette it derives from, rather
 * than once on `:root`. A `var()` inside a custom property is substituted where
 * that property is *declared*, so a lone `:root` definition would freeze the
 * default theme's muted into the border and keep it there through every later
 * palette swap. Deriving from the literal keeps each palette block
 * self-contained, so a re-emit is all a theme change needs.
 */
function paletteCssVars(p: FilPalette): string {
  return `--fil-accent:${p.accent};--fil-accent-ink:${p.accentInk};--fil-accent-text:color-mix(in srgb,${p.accent} 65%,${p.text});--fil-panel:${p.panel};--fil-panel-alt:${p.panelAlt};--fil-text:${p.text};--fil-muted:${p.muted};--fil-border:color-mix(in srgb,${p.muted} 55%,transparent);--fil-danger:${p.danger};--fil-ok:${p.ok};`;
}

const MOTION_OFF_CSS = `
:root[data-fil-motion="off"] .fil-node-shell [class$="-root"]:not(.fil-flat),
:root[data-fil-motion="off"] .fil-node-shell [class$="-root"]:not(.fil-flat)::before,
:root[data-fil-motion="off"] .fil-node-shell [class$="-root"]:not(.fil-flat)::after {
  animation: none !important;
}
`;

/**
 * Neo-Tactile "glass" surface tokens — extracted from the original hardcoded
 * OpticScanner CSS so every node shares one source of truth. Cyan is the
 * current default; a future style variant only needs to reassign these.
 * `--fil-surface-*` = the node container; `--fil-glass-*`/`--fil-field-*`/
 * `--fil-pill-*` = inner fields, textareas and pill buttons.
 */
const SURFACE_VARS_CYAN =
  "--fil-surface-bg:rgba(100,180,220,0.06);" +
  "--fil-surface-border:rgba(0,255,255,0.18);" +
  "--fil-surface-radius:20px;" +
  "--fil-surface-blur:10px;" +
  "--fil-surface-shadow:0 8px 24px rgba(0,0,0,0.35), inset 0 1px 0 rgba(255,255,255,0.08);" +
  "--fil-glass-bg:rgba(50,80,120,0.18);" +
  "--fil-glass-border:rgba(0,150,200,0.35);" +
  "--fil-field-radius:10px;" +
  "--fil-pill-radius:17px;" +
  "--fil-pill-bg:rgba(255,255,255,0.06);" +
  "--fil-pill-border:rgba(0,150,200,0.4);";

/**
 * Neutral overlays used for "one step up from the panel" surfaces — section
 * headers, segmented-control troughs, toggle tracks, inset fields. They used to
 * be written inline as `rgba(255,255,255,0.04…0.16)` in a dozen components,
 * which is why the light theme lost them: a white wash over an already-light
 * panel is invisible, and `rgba(0,0,0,0.35)` inset fields turned dark text into
 * dark-on-dark. As tokens they can flip polarity per theme — see
 * `OVERLAY_VARS_LIGHT`, which tints with the light theme's ink instead.
 */
const OVERLAY_VARS_DARK =
  "--fil-surface-1:rgba(255,255,255,0.04);" +
  "--fil-surface-2:rgba(255,255,255,0.08);" +
  "--fil-surface-3:rgba(255,255,255,0.14);" +
  "--fil-inset:rgba(0,0,0,0.35);";

const OVERLAY_VARS_LIGHT =
  "--fil-surface-1:rgba(28,36,48,0.05);" +
  "--fil-surface-2:rgba(28,36,48,0.09);" +
  "--fil-surface-3:rgba(28,36,48,0.16);" +
  "--fil-inset:rgba(255,255,255,0.6);";

/** Light-theme surface: softer tint, same geometry. */
const SURFACE_VARS_LIGHT =
  "--fil-surface-bg:rgba(70,130,170,0.08);" +
  "--fil-surface-border:rgba(40,120,160,0.28);" +
  "--fil-surface-radius:20px;" +
  "--fil-surface-blur:10px;" +
  "--fil-surface-shadow:0 8px 24px rgba(40,60,90,0.18), inset 0 1px 0 rgba(255,255,255,0.5);" +
  "--fil-glass-bg:rgba(120,160,200,0.16);" +
  "--fil-glass-border:rgba(40,120,160,0.3);" +
  "--fil-field-radius:10px;" +
  "--fil-pill-radius:17px;" +
  "--fil-pill-bg:rgba(30,60,90,0.06);" +
  "--fil-pill-border:rgba(40,120,160,0.35);";

/**
 * Token roles worth spelling out, since two of them look interchangeable and
 * are not:
 * - `--fil-muted` — *text* only (labels, hints, placeholders). Every palette
 *   above keeps it ≥4.5:1 against its own `panel`.
 * - `--fil-border` — field/control outlines. Derived from `--fil-muted` so it
 *   tracks the theme, but knocked back to 55% opacity: the full-strength muted
 *   that inputs used to borrow is a text weight and read as a heavy box.
 * - `--fil-accent` vs `--fil-accent-text` — the raw accent is a *fill and
 *   outline* color. As small text on a panel it measures 3.10:1 on the light
 *   palette and 4.19:1 on Pixaroma, under the 4.5:1 floor, so accent-colored
 *   labels (active tab, selected option, status badge) use `--fil-accent-text`:
 *   the accent pulled 35% toward the theme's own text color, which lands the
 *   whole set at 5.17–11.01:1 while keeping the hue recognisable. Derived rather
 *   than hand-listed so a future palette is safe without extra bookkeeping.
 *   Icons stay on the raw accent — glyphs are non-text and only need 3:1.
 * - `--fil-control-h` (26px) — the height of EVERY interactive control, matching
 *   Pixaroma standard (26px for regular controls, 24px for icon buttons).
 * - `--fil-label-col` (32%) — the width of the label column in every labelled
 *   row. Each row widget used to size its own label track to its own text
 *   (`minmax(auto, max-content)`), so the left edge of the *controls* moved from
 *   row to row: "CFG" started its field 40px earlier than "After generate". One
 *   shared width is what makes a stack of rows read as a column. Labels that do
 *   not fit are ellipsised, and a node with unusually long labels can widen the
 *   track by setting the variable on its own root.
 *
 * Inject the FiL_Design_ImageMind CSS variables on `:root` exactly once, plus three extra
 * (initially empty) `<style>` tags reserved for runtime theme switching —
 * see `applyFilTheme()` and `applyFilBaseTheme()`. Safe to call from any module
 * — duplicates are skipped via an id guard.
 *
 * Tag order matters and is the reason these are separate elements. All four
 * write `:root`, so they have equal specificity and the last one in the head
 * wins: base stylesheet → auto light/dark base → explicitly chosen theme →
 * theme flourishes. That ordering is what lets Cyberpunk stay Cyberpunk on a
 * light canvas while the default theme follows ComfyUI.
 */
export function injectFilBrandVars(): void {
  if (typeof document === "undefined") return;
  if (document.getElementById("fil-brand-vars")) return;
  const el = document.createElement("style");
  el.id = "fil-brand-vars";
  el.textContent = `:root{${paletteCssVars(FIL_PALETTE)}--fil-radius:5px;--fil-node-pad:6px 8px 14px 8px;--fil-node-gap:4px;--fil-row-pad:3px 6px;--fil-control-h:26px;--fil-label-col:32%;--fil-input-border:rgba(240,138,69,0.35);${SURFACE_VARS_CYAN}${OVERLAY_VARS_DARK}}
/* The light palette used to live here under a .comfy-theme-light selector. That
 * class is absent on current ComfyUI builds, so the block never matched — it is
 * emitted into the fil-theme-base tag now, driven by detectComfyBase(). */
.comfy-multiline-input{border-color:var(--fil-input-border) !important;}
/* Shared "Neo-Tactile" glass surface for every node body (scoped to the Vue
 * shell so it only hits node roots). Values live in the fil-surface and
 * fil-glass tokens above, so a future style just reassigns the tokens.
 *
 * :not(.fil-flat) is the opt-out, and every theme override of this rule
 * carries it too. A panel that is one compact row of already-bordered
 * controls (Seed) gets a card drawn around a card; it used to cancel that
 * locally in its own scoped CSS, which worked against THIS rule (0,2,0) and
 * silently lost to every themed copy of it (:root[data-fil-theme=...]
 * .fil-node-shell [class$="-root"], 0,3,0) - so the frame came back as soon
 * as a theme was on, measured live under nft_vibe. Opting out in the
 * selector itself cannot lose a specificity race, and it takes the themes'
 * ::before frames (pipboy, neo_emerald) with it, which a property-level
 * override never could.
 *
 * NOTE for future edits: this whole block is a JS template literal, so a
 * backtick or a dollar-brace interpolation opener inside these comments
 * ends (or breaks) the string. Keep them out. */
.fil-node-shell [class$="-root"]:not(.fil-flat){
  background:var(--fil-surface-bg);
  border:none;
  border-radius:var(--fil-surface-radius);
  backdrop-filter:blur(var(--fil-surface-blur));
  box-shadow:var(--fil-surface-shadow);
  overflow:hidden;
}`;
  document.head.appendChild(el);

  themeBaseEl = document.createElement("style");
  themeBaseEl.id = "fil-theme-base";
  document.head.appendChild(themeBaseEl);

  themeVarsEl = document.createElement("style");
  themeVarsEl.id = "fil-theme-vars";
  document.head.appendChild(themeVarsEl);

  themeEffectsEl = document.createElement("style");
  themeEffectsEl.id = "fil-theme-effects";
  document.head.appendChild(themeEffectsEl);

  // The same title bar and frame the canvas paints, for the renderer that has
  // no canvas — see `styles/vueNodeSkin.ts`. Its own tag so the rules can be
  // read (and re-rendered on a theme switch) without threading through the
  // effects string above.
  vueSkinEl = document.createElement("style");
  vueSkinEl.id = "fil-vue-node-skin";
  document.head.appendChild(vueSkinEl);

  // Last tag on purpose, and the attribute is doubled on purpose.
  //
  // The blur this overrides is declared in two places: the shared surface rule
  // above (via `--fil-surface-blur`) and, for the glass themes, a second
  // `backdrop-filter` of their own in THEME_EFFECTS — several of those carry
  // `!important` already. A single `[data-fil-canvas-moving]` would tie with a
  // theme's `[data-fil-theme="…"]` on specificity and be decided by document
  // order, which is exactly the kind of thing that silently stops working when
  // a tag moves. Repeating the attribute selector wins outright instead.
  //
  // Set and cleared by `nodes2/installers/canvasMotion.ts`, which is also where
  // the reasoning for dropping the blur at all is written down.
  //
  // Not to be confused with `data-fil-motion` (MOTION_OFF_CSS above), despite
  // the names: that one is a user setting that freezes decorative animation for
  // good, this one is transient state lasting as long as a drag.
  const perfEl = document.createElement("style");
  perfEl.id = "fil-perf";
  perfEl.textContent = `:root[data-fil-canvas-moving][data-fil-canvas-moving] .fil-node-shell [class$="-root"]:not(.fil-flat){backdrop-filter:none !important;}`;
  document.head.appendChild(perfEl);
}

/**
 * Is ComfyUI itself currently light or dark?
 *
 * The `.comfy-theme-light` class this extension used to key the light palette
 * off is not present on current ComfyUI builds — verified against a running
 * 8188: switching `Comfy.ColorPalette` to a light palette changes
 * `--bg-color`/`--fg-color` (written as an inline style on `<html>`) and adds no
 * class anywhere, so the entire light block was dead code.
 *
 * Reading the luminance of `--bg-color` instead works for any palette, including
 * third-party and user-made ones, which a hardcoded list of palette names would
 * miss. Falls back to "dark" when the variable is missing or unparseable —
 * that is the historical behaviour, so an unknown value cannot make things worse.
 */
export function detectComfyBase(): FilBaseTheme {
  if (typeof document === "undefined") return "dark";
  const raw = getComputedStyle(document.documentElement).getPropertyValue("--bg-color").trim();
  const lum = relativeLuminance(raw);
  if (lum == null) return "dark";
  return lum > 0.4 ? "light" : "dark";
}

/** sRGB relative luminance per WCAG, or null if the color isn't a plain hex/rgb(). */
function relativeLuminance(color: string): number | null {
  let rgb: [number, number, number] | null = null;
  const hex = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(color);
  if (hex) {
    const h = hex[1].length === 3 ? hex[1].replace(/./g, (c) => c + c) : hex[1];
    rgb = [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  } else {
    const m = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)/i.exec(color);
    if (m) rgb = [Number(m[1]), Number(m[2]), Number(m[3])];
  }
  if (!rgb) return null;
  const [r, g, b] = rgb.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/**
 * Follow ComfyUI's own light/dark mode. Only affects the "default" theme — see
 * `resolvePalette`. Callers should pair this with `reapplyThemeToGraph`, since
 * LiteGraph node title/body colors are JS properties, not CSS.
 */
export function applyFilBaseTheme(base: FilBaseTheme): void {
  currentBase = base;
  renderTheme();
}

/**
 * Switch the FiL_Design_ImageMind theme at runtime — no page reload needed. Vue widget
 * CSS updates instantly since every component reads `var(--fil-*)`, never a
 * hardcoded hex. LiteGraph's native node title/body colors are plain JS
 * properties (not CSS-driven though), so callers must separately loop
 * existing graph nodes and reassign `.color`/`.bgcolor` from `ACTIVE_PALETTE`
 * — see `nodes2/nodeStyle.ts::reapplyThemeToGraph`, which does that right
 * after calling this (invoked from `themeSettings.ts::onThemeChange`).
 */
export function applyFilTheme(_theme: string): void {
  currentTheme = "default";
  renderTheme();
}

/**
 * Push `currentTheme` + `currentBase` into `ACTIVE_PALETTE` and the two style
 * tags. Single writer, so the two setters above can never disagree about which
 * palette is live.
 */
function renderTheme(): void {
  Object.assign(ACTIVE_PALETTE, resolvePalette());
  if (typeof document === "undefined") return;
  document.documentElement.dataset.filTheme = currentTheme;
  document.documentElement.dataset.filBase = currentBase;

  if (document.documentElement.hasAttribute("data-fil-modern")) {
    const { accent, panel, panelAlt, muted } = panelTheme(currentTheme);
    Object.assign(ACTIVE_PALETTE, { accent, panel, panelAlt, muted, text: "#f5f5f5",
      accentInk: "#121212", danger: "#ff9393", ok: "#78dba0" });
    if (themeBaseEl) themeBaseEl.textContent = "";
    if (themeVarsEl) themeVarsEl.textContent = `:root{${paletteCssVars(ACTIVE_PALETTE)}${panelVars(currentTheme)}}`;
    // Old theme effects target generic buttons and inputs, including Comfy settings.
    if (themeEffectsEl) themeEffectsEl.textContent = MOTION_OFF_CSS;
    if (vueSkinEl) vueSkinEl.textContent = vueNodeSkinCss("default");
    document.dispatchEvent(new Event("fil-panel-theme"));
    return;
  }

  // Light base: the light palette plus its surface and overlay tokens, which is
  // what the dead `.comfy-theme-light` block used to carry.
  //
  // Gated on the light palette actually having won, not merely on ComfyUI being
  // light. The tag below only overrides palette colors, not surfaces — so
  // emitting this whenever the canvas was light left an explicitly chosen dark
  // theme (Cyberpunk on a light ComfyUI) with light overlays and a white
  // `--fil-inset`, i.e. a near-white field inside a near-black panel.
  if (themeBaseEl) {
    themeBaseEl.textContent =
      resolvePalette() === FIL_PALETTE_LIGHT
        ? `:root{${paletteCssVars(FIL_PALETTE_LIGHT)}--fil-input-border:rgba(201,104,44,0.35);${SURFACE_VARS_LIGHT}${OVERLAY_VARS_LIGHT}}`
        : "";
  }
  // Left empty for "default" so the base tag above governs unopposed.
  if (themeVarsEl) {
    themeVarsEl.textContent =
      currentTheme === "default"
        ? ""
        : `:root{${paletteCssVars(THEMES[currentTheme] ?? FIL_PALETTE)}}`;
  }
  if (themeEffectsEl) themeEffectsEl.textContent = MOTION_OFF_CSS;
  if (vueSkinEl) vueSkinEl.textContent = vueNodeSkinCss(currentTheme);
}
