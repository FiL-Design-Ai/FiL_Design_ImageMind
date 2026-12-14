import type { LGraphNode } from "@/types/comfy";

export const instructionDefaults = {
  style: "precise", creativity: 0.7, length: "targeted", target_language: "auto",
} as const;

/** Snapshot at creation, before the async Vue panel mounts. Loading a graph
 * must never apply a different user's local defaults to an old instruction. */
export function restoreInstructionSettings(node: LGraphNode, saved?: unknown) {
  const key = "fil_assist_instruction_settings";
  const props = (saved as { properties?: Record<string, unknown> })?.properties;
  let settings = props?.[key] ?? props?.fil_assist_settings;
  if (saved === undefined) {
    try {
      const raw = localStorage.getItem("fil_assist_default_settings_instruction")
        ?? localStorage.getItem("fil_assist_default_settings");
      if (raw) settings = JSON.parse(raw);
    } catch { /* Storage can be disabled or contain an invalid old value. */ }
  }
  node.properties ??= {};
  node.properties[key] = settings && typeof settings === "object" && !Array.isArray(settings)
    ? { ...instructionDefaults, ...settings } : { ...instructionDefaults };
}
