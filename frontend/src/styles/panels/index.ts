import type { FilThemeName } from "../brand";
import neon from "./neon.css?inline";
import neonSave from "./neon-save.css?inline";
import night from "./night.css?inline";
import nightSave from "./night-save.css?inline";
import fallout from "./fallout.css?inline";
import falloutSave from "./fallout-save.css?inline";
import vault from "./vault.css?inline";
import vaultSave from "./vault-save.css?inline";
import robco from "./robco.css?inline";
import robcoSave from "./robco-save.css?inline";
import classic from "./classic.css?inline";
import classicSave from "./classic-save.css?inline";

interface PanelSkin { frame: string; save: string }

// Return CSS to the existing theme lifecycle. No persistent styles on foreign nodes.
const skins: Partial<Record<FilThemeName, PanelSkin>> = {
  cyberpunk: { frame: neon, save: neonSave },
  cyberpunk_2077: { frame: night, save: nightSave },
  fallout: { frame: fallout + vault, save: falloutSave + vaultSave },
  robco: { frame: fallout + robco, save: falloutSave + robcoSave },
  pipboy: { frame: classic, save: classicSave },
};
const plain = { frame: "", save: "" };

export function panelSkin(name: FilThemeName): PanelSkin {
  return skins[name] ?? plain;
}
