import { defineAsyncComponent, toRaw } from "vue";
import type { LGraphNode } from "@/types/comfy";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { addFilDomWidget, unmountAllFilWidgets } from "@/nodes2/domWidgetHost";
import { registerStyledNode } from "@/nodes2/nodeStyle";
import { hideNativeWidget } from "@/nodes2/util";
import { mountSaveImagePanel, type SaveImagePanelController, type SaveImagePanelState } from "@/components/nodes/saveImagePanel.js";

const SaveImagePanel = defineAsyncComponent(() => import("@/components/nodes/SaveImagePanel.vue"));

export const saveImageNode: NodeModule = {
  id: "FiLSaveImage",
  register(nodeType) {
    registerStyledNode(nodeType, {
      minSize: [360, 260],
      initialWidth: 460,
      family: "image",
      description: "Save and preview image batches.",
      badges: [{ text: "Save", color: "#a4fe1b", text_color: "#121212" }],
    });

    const panels = new WeakMap<LGraphNode, SaveImagePanelController>();
    const pendingResults = new WeakMap<LGraphNode, unknown>();
    const prototype = nodeType.prototype;
    const created = prototype.onNodeCreated;
    const configured = prototype.onConfigure;
    const executed = prototype.onExecuted;
    const removed = prototype.onRemoved;

    prototype.onNodeCreated = function (this: LGraphNode, ...args: unknown[]) {
      const result = created?.apply(this, args);
      if (!this.addDOMWidget) return result;
      const settings = hideNativeWidget(this, "settings");
      if (!settings) return result;

      const owner = toRaw(this);
      const state = Object.defineProperty({}, "mount", {
        value: (host: HTMLElement) => {
          const panel = mountSaveImagePanel(host, this, settings, () => this.setDirtyCanvas?.(true, true));
          panels.set(owner, panel);
          panel.results(pendingResults.get(owner));
          pendingResults.delete(owner);
          return () => {
            panel.dispose();
            panels.delete(owner);
          };
        },
      }) as SaveImagePanelState;
      addFilDomWidget(this, "fil_save_panel", SaveImagePanel, { state, height: 540, growable: true });
      return result;
    };

    prototype.onConfigure = function (this: LGraphNode, ...args: unknown[]) {
      const result = configured?.apply(this, args);
      panels.get(toRaw(this))?.loadState();
      return result;
    };

    prototype.onExecuted = function (this: LGraphNode, message: unknown, ...args: unknown[]) {
      const result = executed?.call(this, message, ...args);
      const rows = (message as { fil_results?: unknown } | undefined)?.fil_results;
      const owner = toRaw(this);
      const panel = panels.get(owner);
      if (panel) panel.results(rows);
      else if (rows) pendingResults.set(owner, rows);
      return result;
    };

    prototype.onRemoved = function (this: LGraphNode, ...args: unknown[]) {
      pendingResults.delete(toRaw(this));
      unmountAllFilWidgets(this);
      return removed?.apply(this, args);
    };
  },
};
