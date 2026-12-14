import { inputConnected } from "@/nodes2/graphAccess";
/**
 * Build the ComfyUI extension object for the FiL_Design_ImageMind frontend.
 *
 * Keeps the same surface as the legacy `web/fil_design_imagemind.js` entrypoint:
 *   - `name`
 *   - `settings` — declarative settings panel entries
 *   - `setup` — eager installers (toasts, connection FX, shortcuts, ...)
 *   - `getCustomWidgets` — kept for the ComfyUI contract; no custom types left
 *   - `beforeRegisterNodeDef` — dispatch into per-node registration modules
 *   - `graphToPrompt` — soft preflight warnings (e.g. OpticScanner missing config)
 *
 * Node modules live in `src/nodes2/nodes/` and are looked up by canonical id.
 * Settings modules live in `src/stores/settings/` and contribute `ALL_SETTINGS`.
 */
import type { ComfyApp, ComfyExtension, ComfyNodeData, LGraphNodeType } from "@/types/comfy";
import { NODE_MODULES } from "@/nodes2/nodeRegistry";
import { tintForeignNode } from "@/nodes2/foreignNodeTint";
import { installToasts } from "@/nodes2/installers/toasts";
import { installRunButtonFx } from "@/nodes2/installers/runButtonFx";
import { installProviderManager } from "@/nodes2/installers/providerManager";
import { installHelpToolbar } from "@/nodes2/installers/helpToolbar";
import { installShortcuts } from "@/nodes2/installers/shortcuts";
import { installWireless } from "@/nodes2/installers/wireless";
import { installWirelessDashboard } from "@/nodes2/installers/wirelessDashboard";
import { installWorkflowGalleryModal } from "@/nodes2/installers/workflowGalleryModal";
import { restorePauseOutputs } from "@/nodes2/nodes/pause";
import { installShowAnyEarlyResults, restoreShowAnyOutputs } from "@/nodes2/nodes/show_any";
import { migratePauseWorkflow } from "@/nodes2/pauseWorkflow";
import { restorePrimitiveValues } from "@/nodes2/primitiveWorkflow";
import { installCanvasMotion } from "@/nodes2/installers/canvasMotion";
import { installSmartFixNode } from "@/nodes2/installers/smartFixNode";
import { wirelessBottomPanelTab } from "@/nodes2/installers/wirelessPanel";
import { beginGraphConfigure, endGraphConfigure, invalidateWirelessPlan, liveTreePlan, type WirelessGraph } from "@/nodes2/wireless";
import { filCommands, filKeybindings } from "@/composables/useShortcuts";
import { paletteCommands } from "@/styles/comfyPalette";
import { ALL_SETTINGS } from "@/stores/settings/allSettings";
import { applyStartupLogLevel } from "@/stores/settings/loggingSettings";
import { applyStartupTheme } from "@/stores/settings/themeSettings";
import { registerFilTypeColors } from "@/nodes2/slotTypeColors";
import { installGlobalUndoGuardListener } from "@/nodes2/graphUndoGuard";
import { readSetting } from "@/stores/settings/providerSettings";
import { EXTENSION_NAME, LOG_TAG, ROUTE_PREFIX } from "@/constants/brand";

const NODE_CONTRACT_ENDPOINT = `${ROUTE_PREFIX}/node_contracts`;

// The wheel guard used to be installed here, at module import, to bind ahead
// of every other extension's setup hook. It now installs on the first mounted
// FiL widget instead (nodes2/domWidgetHost.ts): a capture-phase listener on
// `window` outruns core's canvas-bound forwarder whenever it is added, and an
// install whose graphs contain no FiL node has no business touching the wheel
// at all.

// Seed randomization for FiLSeed/FiLHighResFix/FiLOpticScanner used to be
// resolved here via this `graphToPrompt` hook mutating the queued prompt.
// That hook never fires on queue in this frontend version (comfyui_frontend_
// package 1.45.21's executionUtil.ts builds the prompt without invoking any
// extension hooks) — verified live by wrapping the registered extension
// object and observing zero invocations across real queuePrompt() calls.
// All three nodes now drive ComfyUI core's own native, always-working
// `control_after_generate` widget instead (see seed.ts/Seed.vue,
// hiresfix.ts/HiResFix.vue, scanner.ts/OpticScanner.vue). Only the
// OpticScanner "no config connected" warning below still runs through this
// hook, for whatever secondary code paths do still call it.
function migrateLegacySettings(app: ComfyApp): void {
  try {
    const ui = app?.ui as { settings?: { getSettingValue?: (k: string) => unknown; setSettingValue?: (k: string, v: unknown) => void } } | undefined;
    const settings = ui?.settings;
    if (!settings?.getSettingValue || !settings?.setSettingValue) return;

    // Migrate Theme Scope
    const currentScope = String(settings.getSettingValue("FiL_Design_ImageMind.Appearance.Scope") || "");
    if (currentScope === "FiL nodes + directly connected" || currentScope === "FiL + Connected") {
      settings.setSettingValue("FiL_Design_ImageMind.Appearance.Scope", "+ Connected");
    } else if (currentScope === "FiL nodes only") {
      settings.setSettingValue("FiL_Design_ImageMind.Appearance.Scope", "FiL only");
    }

    // Migrate Language
    const currentLang = String(settings.getSettingValue("FiL_Design_ImageMind.Language") || "");
    if (currentLang === "en") {
      settings.setSettingValue("FiL_Design_ImageMind.Language", "English");
    } else if (currentLang === "ru") {
      settings.setSettingValue("FiL_Design_ImageMind.Language", "Русский");
    }
  } catch (error) {
    console.warn(`${LOG_TAG} failed to migrate legacy settings:`, error);
  }
}

function graphToPromptPreflight(prompt: unknown): unknown {
  try {
    const app = (globalThis as unknown as { app?: ComfyApp }).app;
    const nodes = (app?.graph as { _nodes?: unknown[] })?._nodes ?? [];
    for (const node of nodes) {
      const n = node as {
        comfyClass?: string; id?: number; inputs?: Array<{ name: string; link: unknown }>;
      };
      if (n.comfyClass === "FiLOpticScanner") {
        const configSlot = n.inputs?.find((input) => input.name === "config");
        if (!inputConnected(n, configSlot)) {
          console.warn(`${LOG_TAG} Optic Scanner #${n.id} has no Provider Loader wired to its "config" slot — execution will fail.`);
        }
      }
    }
  } catch (error) {
    console.warn(`${LOG_TAG} preflight fallback:`, error);
  }
  return prompt;
}

export function createFilExtension(app: ComfyApp): ComfyExtension {
  // Node types whose FiL module already ran. The catch-up in `setup` and the
  // `beforeRegisterNodeDef` hook can both reach the same type.
  const registeredTypes = new WeakSet<object>();

  const extension: ComfyExtension = {
    name: EXTENSION_NAME,

    // Declarative settings — registered BEFORE setup so the panel renders
    // even if a later installer throws.
    settings: ALL_SETTINGS,

    // One command, one binding: Shift+? opens the keyboard cheatsheet. It goes
    // through the host's own `commands`/`keybindings` API, so the key shows up
    // in ComfyUI's keybinding settings and the user can rebind or clear it —
    // which is the answer to the objection that sank the previous attempt (a
    // raw capture-phase `document` listener nobody could see or override).
    //
    // The `/` binding for the add-node search does *not* come back. A bare key
    // claimed from every context in the host is a conflict waiting to happen,
    // and focusing core's own search is core's business.
    // The palette export lives here rather than in `filCommands`, which is the
    // keyboard-shortcut set; this one is an action, and it ships with no
    // keybinding on purpose.
    commands: [...filCommands, ...paletteCommands],
    keybindings: filKeybindings,

    // The same two actions in the menu bar under a top-level "FiL Design"
    // group — `loadExtensionMenuCommands` only forwards ids that `commands`
    // above already declares, and `registerMenuGroup` creates a top-level
    // entry the first time it meets a path, so no host-side setup is needed.
    // Without this both actions live only in the command palette and behind
    // Shift+?, which is where discoverability went to die.
    menuCommands: [
      {
        path: ["FiL Design"],
        commands: [
          "FiL_Design_ImageMind.openWorkflowTemplates",
          "FiL_Design_ImageMind.openWirelessDashboard",
          "FiL_Design_ImageMind.helpCheatsheet",
          "FiL_Design_ImageMind.exportThemeAsPalette",
        ],
      },
    ],

    // One tab in the same bottom-panel dock core's own "Shortcuts" tabs live
    // in — the documented extension point (`ComfyBottomPanelTab`'s docstring
    // has the source reference), not a new UI surface bolted on separately.
    // `targetPanel: "shortcuts"` rather than "terminal": this is something to
    // glance at while building the graph, not a log to scroll through.
    // Built by `wirelessBottomPanelTab()`, not inlined here, as a plain
    // function call each time `createFilExtension` runs — a fresh closure per
    // call, matching how every other per-app-instance installer is wired.
    bottomPanelTabs: [wirelessBottomPanelTab()],

    async setup() {
      // All installers are isolated: a throw in one must not break others.
      const installers: Array<() => unknown> = [
        () => installToasts(),
        () => migrateLegacySettings(app),
        () => installProviderManager(app),
        () => installRunButtonFx(app),
        () => installHelpToolbar(app),
        () => installWirelessDashboard(app),
        () => installWorkflowGalleryModal(app),
        // A no-op when the host has `extensionManager` — the commands above
        // already did the work. Only a very old or dev-only ComfyUI falls back
        // to a keydown listener.
        () => installShortcuts(app),
        // Wraps app.graphToPrompt — the pack's only patch of a host method, and
        // the reason is written out in nodes2/wireless/promptBridge.ts.
        () => installWireless(app),
        () => installShowAnyEarlyResults(app),
        // Passive listeners on the canvas element only — see the module for why
        // the panels' backdrop blur is worth dropping mid-drag.
        () => installCanvasMotion(app as { canvas?: { canvas?: HTMLCanvasElement } }),
        () => applyStartupLogLevel((id, fallback) => readSetting(id, fallback, app)),
        () => applyStartupTheme((id, fallback) => readSetting(id, fallback, app)),
        // After the host's own boot-time palette load, so the three FiL-only
        // types (blank in every ComfyUI colour palette — see slotTypeColors.ts)
        // get a colour instead of staying blank until the user touches a
        // theme setting.
        // Prevent global graph Ctrl+Z from accidentally reverting nodes on canvas
        // while typing inside any FiL panel input or interacting with a modal.
        () => installGlobalUndoGuardListener(),
        () => registerFilTypeColors(),
        () => installSmartFixNode(app),
      ];
      for (const install of installers) {
        try {
          install();
        } catch (error) {
          console.warn(`${LOG_TAG} installer ${install.name || "anonymous"} failed:`, error);
        }
      }
      // `beforeRegisterNodeDef` can miss node types that were defined before
      // this extension loaded: on a fresh page the FiL panels then never mount.
      // Run the same registration for those types once the page has settled —
      // running it inside setup itself fails, because the app is not ready yet.
      setTimeout(() => {
        const known = (window as unknown as { LiteGraph?: { registered_node_types?: Record<string, object> } })
          .LiteGraph?.registered_node_types ?? {};
        for (const nodeType of Object.values(known)) {
          const nodeData = (nodeType as { nodeData?: ComfyNodeData }).nodeData;
          if (nodeData && NODE_MODULES[nodeData.name]) {
            void extension.beforeRegisterNodeDef?.(nodeType as LGraphNodeType, nodeData);
          }
        }
      }, 0);
    },

    onNodeOutputsUpdated(outputs) {
      if (!app.graph || !outputs) return;
      restorePauseOutputs(app.graph, outputs);
      restoreShowAnyOutputs(app.graph, outputs);
    },

    getCustomWidgets(): Record<string, unknown> {
      return {};
    },

    async beforeRegisterNodeDef(nodeType: LGraphNodeType, nodeData: ComfyNodeData): Promise<void> {
      if (registeredTypes.has(nodeType)) return;
      const nodeModule = NODE_MODULES[nodeData.name];
      if (!nodeModule) {
        // Someone else's node. It gets a title-bar stripe only if the user set
        // the Appearance scope wider than our own nodes — the hook itself reads
        // that setting per draw, so registering it here costs a wrapper and
        // nothing else. See foreignNodeTint.ts for why this may not touch
        // `color`/`bgcolor`.
        try {
          tintForeignNode(nodeType);
        } catch (error) {
          console.warn(`${LOG_TAG} failed to tint "${nodeData.name}":`, error);
        }
        return;
      }
      try {
        await nodeModule.register(nodeType, nodeData);
        registeredTypes.add(nodeType);
      } catch (error) {
        console.warn(`${LOG_TAG} failed to register "${nodeData.name}":`, error);
      }
    },

    async graphToPrompt(prompt: unknown): Promise<unknown> {
      return graphToPromptPreflight(prompt);
    },

    // Bracket workflow restores for the wireless guard. Loading a graph —
    // fresh open or tab switch, both funnel through `app.loadGraphData` —
    // re-announces every existing link via `onConnectionsChange` in exactly
    // the shape of a wire the user just drew, which made 📡 Channel's
    // target-list modal re-pop on every tab switch. `channel.ts` checks
    // `graphBeingConfigured()` before queueing an ambiguity check; these two
    // hooks are what move that counter. See `nodes2/wireless/graphLoadGuard.ts`.
    async beforeConfigureGraph(graphData: unknown): Promise<void> {
      migratePauseWorkflow(graphData);
      restorePrimitiveValues(graphData, NODE_MODULES);
      beginGraphConfigure();
    },

    async afterConfigureGraph(): Promise<void> {
      endGraphConfigure();
      // Bind unique legacy names before edits can renumber their transmitters.
      invalidateWirelessPlan();
      if (app.graph) liveTreePlan(app.graph as WirelessGraph);
    },
  };
  return extension;
}

// Re-exported for tests and introspection.
export { NODE_CONTRACT_ENDPOINT };
