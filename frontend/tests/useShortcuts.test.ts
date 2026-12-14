import { afterEach, describe, expect, it, vi } from "vitest";
import { installShortcuts } from "@/composables/useShortcuts";
import type { ComfyApp } from "@/types/comfy";

const { openHelp, ensureHelp } = vi.hoisted(() => ({
  openHelp: vi.fn(),
  ensureHelp: vi.fn(),
}));

vi.mock("@/stores/helpStore", () => ({
  useHelpStore: () => ({ value_open: openHelp, ensureHelpDefaultsInjected: ensureHelp }),
}));

vi.mock("@/stores/settings/providerSettings", () => ({
  readSetting: () => true,
}));

function pressHelpShortcut(canvas: unknown) {
  const listen = vi.spyOn(window, "addEventListener");
  installShortcuts({ canvas } as ComfyApp);
  const callback = listen.mock.calls[0][1];
  try {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "?", cancelable: true }));
  } finally {
    window.removeEventListener("keydown", callback, true);
    listen.mockRestore();
  }
}

afterEach(() => vi.clearAllMocks());

describe("help shortcut", () => {
  it("reads the modern selection and ignores a selected group", () => {
    const node = { id: 1, comfyClass: "FiLSeed" };
    pressHelpShortcut({
      graph: { getNodeById: (id: number) => id === node.id ? node : null },
      selectedItems: new Set([node, { id: 1, title: "Group" }]),
      get selected_nodes(): never { throw new Error("Use selectedItems"); },
    });
    expect(openHelp).toHaveBeenCalledExactlyOnceWith("FiLSeed");
  });

  it("uses the node map on an older canvas", () => {
    pressHelpShortcut({ selected_nodes: { 1: { id: 1, comfyClass: "FiLSeed" } } });
    expect(openHelp).toHaveBeenCalledExactlyOnceWith("FiLSeed");
  });
});
