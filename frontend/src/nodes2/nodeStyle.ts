/**
 * Shared styling hook applied to every FiL_Design_ImageMind node before its dedicated
 * registration module runs. Sets minimum sizes, family tag, a help menu
 * entry, and the node's title/body color. Mirrors the legacy
 * `web/core/node_style.js` contract.
 */
import { isModern } from "@/ui/mode";
import type { LGraphNode, LGraphNodeType } from "@/types/comfy";
import { ACTIVE_PALETTE  } from "@/styles/brand";
import { patchRecreateMenuItem } from "@/nodes2/recreateNode";
import { applyFilSlotColors } from "@/nodes2/slotTypeColors";
import { isNodeRunning, isNodeFailed } from "@/composables/useRunButtonFx";

export interface StyledNodeOptions {
  minSize?: [number, number];
  /**
   * Cap the width LiteGraph computes at creation. Its `computeSize()` measures
   * the DOM panel's unconstrained content width (a combo's longest option, a
   * segmented pill's options in a row), which lands row panels at ~400px —
   * visibly wider than native nodes. New nodes start at this width instead;
   * saved workflows keep whatever size they were saved with.
   */
  initialWidth?: number;
  family?: string;
  description?: string;
  badges?: Array<{ text: string; color?: string; text_color?: string }>;
}

const DEFAULT_FAMILY = "fil";

/**
 * A node's declared `badges` (the `opts.badges` this file assigns to the
 * prototype below) never reach LiteGraph's own `drawBadges()`: `LGraphNode`
 * declares `badges: (...)[] = []` as a class field, which — same trap as
 * `color`/`bgcolor` in `registerStyledNode` — runs in every instance's
 * constructor and shadows whatever the prototype holds. `node.badges` reads
 * back `[]` on every node this pack has ever registered a badge for; nothing
 * has ever drawn one.
 * That is a real, separate bug (LiteGraph's built-in badge slot floats
 * *above* the node besides, not inside the title row this reads for) — worth
 * fixing on its own, not silently absorbed into a title-bar treatment. This
 * reads the ORIGINAL prototype value directly, past the instance shadow, so
 * the pill below can use the text a node already declares without waiting on
 * that fix.
 */
export function firstDeclaredBadge(node: LGraphNode): { text: string; color?: string; text_color?: string } | undefined {
  const proto = Object.getPrototypeOf(node) as { badges?: Array<{ text: string; color?: string; text_color?: string }> } | null;
  return proto?.badges?.[0];
}

export function registerStyledNode(nodeType: LGraphNodeType, opts: StyledNodeOptions = {}): void {
  const proto = nodeType as {
    prototype: {
      _filStyled?: boolean;
      minSize?: [number, number];
      _filFamily?: string;
      _filDescription?: string;
      badges?: Array<{ text: string; color?: string; text_color?: string }>;
      size?: [number, number];
      onMenu?: unknown;
      onNodeCreated?: (...a: unknown[]) => unknown;
      onConfigure?: (...a: unknown[]) => unknown;
      getExtraMenuOptions?: (...a: unknown[]) => unknown;
      __filOriginalGetWidgets?: unknown;
      onDrawTitleBar?: unknown;
      onDrawTitleText?: unknown;
    };
  };
  const p = proto.prototype;
  if (p._filStyled) return;
  p._filStyled = true;
  if (opts.minSize) p.minSize = opts.minSize;
  p._filFamily = opts.family ?? DEFAULT_FAMILY;
  p._filDescription = opts.description ?? "";
  if (opts.badges) p.badges = opts.badges;
  // One shared accent across every FiL node (advanced guide §14.4) instead
  // of LiteGraph's default per-category hash color, so the whole extension
  // reads as one family at a glance on a graph with many other nodes.
  //
  // Applied per instance in `onNodeCreated` below, NOT on the prototype. Two
  // reasons, the second fatal:
  //  1. LGraphNode's own constructor assigns `this.color`/`this.bgcolor` as
  //     instance properties (verified against a real ComfyUI instance: the
  //     prototype value was shadowed to `undefined` on every created node),
  //     so a prototype value never reached the canvas anyway.
  //  2. Since ComfyUI frontend 1.4.161 these three fields go through the
  //     node-style store: assigning them to a *node type* — which is what
  //     `beforeRegisterNodeDef` does — runs the tracked setter with the
  //     prototype as `this`, and the prototype is not a tracked node, so it
  //     throws `Cannot read properties of undefined (reading 'color')`. The
  //     throw aborts the node type's whole `register()`, so its styling and
  //     everything after this call silently never applied. Live 27.09.2026:
  //     26 FiL nodes logged "failed to register" for exactly this line.
  //
  // Note: node.color sets Canvas title text color. Set strictly to crisp #ffffff
  // on EVERY theme so LiteGraph canvas text matches DOM header instead of
  // rendering a duplicate colored drop-shadow offset underneath!
  const originalCreated = p.onNodeCreated;
  p.onNodeCreated = function (this: { color?: string; bgcolor?: string; boxcolor?: string; size?: [number, number] }, ...args: unknown[]) {
    const result = originalCreated?.apply(this, args);
    this.color = "#ffffff";
    this.bgcolor = ACTIVE_PALETTE.panelAlt;
    this.boxcolor = ACTIVE_PALETTE.accent;
    if (opts.initialWidth != null && this.size && this.size[0] > opts.initialWidth) {
      this.size[0] = opts.initialWidth;
    }
    applyFilSlotColors(this);
    return result;
  };

  // Slots are rebuilt from the saved workflow on load, past whatever
  // `onNodeCreated` painted — a loaded graph otherwise shows the dejected
  // grey-green default on FIL_HIRES_SCRIPT/FIL_TILE_LAYOUT/FIL_PROVIDER_CONFIG
  // until something else forces a repaint.
  const originalConfigure = p.onConfigure;
  p.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
    const result = originalConfigure?.apply(this, args);
    applyFilSlotColors(this);
    return result;
  };

  /**
   * The title-box dot — also the node's collapse button.
   */
  Object.defineProperty(p, "renderingBoxColor", {
    configurable: true,
    get(this: { boxcolor?: string }) {
      if (isNodeFailed(this)) return ACTIVE_PALETTE.danger;
      // White, not the accent: at rest the dot is ALREADY the accent (the
      // brand mark set just above), so painting the running state the same
      // colour made the indicator invisible — verified live by dispatching
      // the host's own `executing` event and reading the getter back:
      // idle and running both returned #d0ff00 under nft_vibe. White is what
      // LiteGraph itself uses for a triggered node (`renderingBoxColor`:
      // `action_triggered` -> '#FFF'), and no theme accent in this pack is
      // white, so the two states stay distinct on every one of them.
      if (isNodeRunning(this)) return "#ffffff";
      return this.boxcolor ?? ACTIVE_PALETTE.accent;
    },
  });

  p.onDrawTitleText = function (
    this: {
      getTitle?: () => string | null;
      type?: string;
      pinned?: boolean;
      collapsed?: boolean;
      title_buttons?: Array<{ visible?: boolean; getWidth: (c: CanvasRenderingContext2D) => number }>;
    },
    ctx: CanvasRenderingContext2D,
    titleHeight: number,
    size: [number, number],
    _scale: number,
    titleFontStyle: string,
    selected: boolean,
  ) {
    // Easy-Use themes paint the native title immediately after this hook.
    if (globalThis.document?.body?.classList.contains("comfyui-easyuse")) return;
    if ((globalThis as { app?: { canvas?: { low_quality?: boolean } } }).app?.canvas?.low_quality) return;
    const liteGraph = (globalThis as { LiteGraph?: Record<string, unknown> }).LiteGraph;
    ctx.font = titleFontStyle;
    const raw = String(this.getTitle?.() ?? `❌ ${this.type}`) + (this.pinned ? "📌" : "");
    if (!raw) return;
    ctx.shadowColor = "transparent";
    ctx.shadowBlur = 0;
    ctx.shadowOffsetX = 0;
    ctx.shadowOffsetY = 0;
    ctx.fillStyle = selected
      ? ((liteGraph?.NODE_SELECTED_TITLE_COLOR as string | undefined) ?? ACTIVE_PALETTE.accent)
      : "#ffffff";
    let avail = size[0] - titleHeight * 2;
    if (this.title_buttons?.length) {
      let buttonsWidth = 0;
      for (const button of this.title_buttons) if (button.visible) buttonsWidth += button.getWidth(ctx) + 2;
      if (buttonsWidth > 0) avail -= buttonsWidth - 20;
    }
    let text = raw;
    if (this.collapsed) {
      text = raw.substr(0, 20);
    } else if (avail > 0 && ctx.measureText(raw).width > avail) {
      while (text.length > 1 && ctx.measureText(`${text}…`).width > avail) text = text.slice(0, -1);
      text += "…";
    }
    const textY = (liteGraph?.NODE_TITLE_TEXT_Y as number | undefined) ?? 20;
    const textX = Math.round(titleHeight * 0.95);
    ctx.textAlign = "left";
    ctx.fillText(text, textX, textY - titleHeight);
  };

  // Dark title bar with a left accent stripe instead of a solid accent fill.
  //
  // The host's 5th argument, `fgcolor`, is deliberately ignored. It is
  // `node.renderingColor` — i.e. `node.color`, which this file pins to `#ffffff`
  // a few lines up for a reason that has nothing to do with the stripe. The
  // branches below used to read `fgcolor || <theme colour>`, so the `||` never
  // fell through and every single-stripe theme drew a WHITE bar where its accent
  // was meant to be. Naming the colour outright is also what lets
  // `styles/vueNodeSkin.ts` reproduce the same bar in CSS: there is no `fgcolor`
  // to consult on that side.
  p.onDrawTitleBar = function (
    this: { collapsed?: boolean },
    ctx: CanvasRenderingContext2D,
    titleHeight: number,
    size: [number, number],
  ) {
    const radius = (globalThis as { LiteGraph?: { ROUND_RADIUS?: number } }).LiteGraph?.ROUND_RADIUS ?? 8;
    const collapsed = Boolean(this.collapsed);
    ctx.fillStyle = ACTIVE_PALETTE.panel;
    ctx.beginPath();
    ctx.roundRect(0, -titleHeight, size[0], titleHeight, collapsed ? [radius] : [radius, radius, 0, 0]);
    ctx.fill();

      const stripeWidth = 3;
      ctx.fillStyle = ACTIVE_PALETTE.accent;
      ctx.beginPath();
      ctx.roundRect(0, -titleHeight, stripeWidth, titleHeight, collapsed ? [radius, 0, 0, radius] : [radius, 0, 0, 0]);
      ctx.fill();
  };

  type MenuFn = (...a: unknown[]) => unknown;
  let current = p.getExtraMenuOptions as MenuFn | undefined;
  let wrapped: MenuFn | undefined;
  let wrappedFor: MenuFn | undefined;
  Object.defineProperty(p, "getExtraMenuOptions", {
    configurable: true,
    get() {
      if (wrapped && wrappedFor === current) return wrapped;
      const inner = current;
      wrappedFor = current;
      wrapped = function (this: LGraphNode, ...args: unknown[]) {
        const result = inner?.apply(this, args);
        const options = args[1] as unknown[] | undefined;
        if (Array.isArray(options)) patchRecreateMenuItem(this as Parameters<typeof patchRecreateMenuItem>[0], options);
        return result;
      };
      return wrapped;
    },
    // `this` here is the assignment's receiver, not necessarily `p` — an
    // inherited accessor's setter runs with `this` bound to whatever object
    // the assignment was written on (JS spec, not our choice). Most
    // extensions patch the classic way, on the prototype itself
    // (`nodeType.prototype.getExtraMenuOptions = ...`), and that path needs
    // to keep landing in the shared `current` so the lazy getter above still
    // sees it. But cg-use-everywhere (and others) patch per node *instance*
    // (`node.getExtraMenuOptions = ...`), expecting the assignment to shadow
    // on that one node the way a plain prototype method would. Before this
    // check both paths wrote to the same `current` closure, so every
    // FiLOpticScanner (or any styled node) dropped on the graph re-wrapped
    // the one shared function one more layer deep — the "Reject UE Links /
    // UE Connectable Inputs / Add UE broadcasting" block from cg-use-
    // everywhere came back once per node of that type that had ever been
    // created, stacked into a single node's context menu.
    set(this: unknown, value: MenuFn) {
      if (this === p) {
        current = value;
      } else {
        Object.defineProperty(this as object, "getExtraMenuOptions", {
          value,
          writable: true,
          configurable: true,
          enumerable: true,
        });
      }
    },
  });
}

/**
 * Re-colors every already-placed FiL_Design_ImageMind node on the current graph to
 * `ACTIVE_PALETTE` — needed because switching themes (see
 * `styles/brand.ts applyFilTheme`) only affects *new* nodes automatically
 * (`onNodeCreated` reads `ACTIVE_PALETTE` live); nodes dropped under a
 * previous theme keep their `color`/`bgcolor` instance properties frozen at
 * whatever they were assigned at creation time otherwise.
 */
export function reapplyThemeToGraph(app: unknown): void {
  const nodes = (
    app as {
      graph?: {
        _nodes?: Array<{
          type?: string;
          boxcolor?: string;
          _filFamily?: string;
          color?: string;
          bgcolor?: string;
          properties?: Record<string, unknown>;
        }>;
      };
    }
  ).graph?._nodes;
  if (!nodes) return;
  for (const node of nodes) {
    if (!node._filFamily) continue;
    if (node.properties?.fil_custom_color) continue;
    if (node.type && isModern(node.type)) {
      node.color = ACTIVE_PALETTE.panelAlt;
      node.bgcolor = ACTIVE_PALETTE.panel;
      node.boxcolor = ACTIVE_PALETTE.accent;
    } else {
      node.color = "#ffffff";
      node.bgcolor = ACTIVE_PALETTE.panelAlt;
    }
    // Belt-and-braces alongside `registerFilTypeColors()` (called by the
    // theme-switch path in `filExtension.ts`): that call fixes the host's
    // shared type→colour maps, this one fixes any already-placed node whose
    // own slots got their `color_on`/`color_off` cleared by something else
    // touching the graph in between.
    applyFilSlotColors(node);
  }
  const canvas = (app as { canvas?: { setDirty?: (a: boolean, b: boolean) => void } }).canvas;
  canvas?.setDirty?.(true, true);
}
