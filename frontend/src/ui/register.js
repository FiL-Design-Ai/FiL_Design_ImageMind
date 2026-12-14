import { app } from "/scripts/app.js";
import { configurePanels, isModern } from "./mode.js";
import { install as scanner } from "./scanner/scanner-review.js";
import { install as dataset } from "./dataset/dataset.js";
import { install as provider } from "./provider/provider.js";
import { install as lora } from "./lora/lora.js";
import { panelRuntime } from "./shared/runtime.js";
import "./jelly/jelly.css";
import "./shared/preview.css";
import "./shared/prompt-director-preview.css";
import "./shared/two-stage.css";
import "./shared/rubber.css";
import scannerCSS from "./scanner/scanner-review.css?inline";
import datasetCSS from "./dataset/dataset.css?inline";
import providerCSS from "./provider/provider.css?inline";
import loraCSS from "./lora/lora.css?inline";
import { preserveFrameColors } from "./shared/frame-colors.js";

const panels = new Map([
  ["FiLOpticScanner", [scanner, scannerCSS]],
  ["FiLProviderLoader", [provider, providerCSS]],
  ["FiLDatasetForge", [dataset, datasetCSS]],
  ["FiLLoraLoader", [lora, loraCSS]],
]);

export function registerPanels(extension, ids) {
  const register = extension.beforeRegisterNodeDef;
  const installed = new WeakSet();
  const styled = new Set();
  configurePanels(ids);
  extension.beforeRegisterNodeDef = async function (type, def) {
    await register.call(this, type, def);
    if (!isModern(def.name) || installed.has(type)) return;
    installed.add(type);
    preserveFrameColors(type.prototype);
    if (!panels.has(def.name)) return;
    const [install, css] = panels.get(def.name);
    if (!styled.has(def.name)) {
      const sheet = document.createElement("style");
      sheet.textContent = css;
      document.head.append(sheet);
      styled.add(def.name);
    }
    install(type);
  };
  app.registerExtension(panelRuntime);
}
