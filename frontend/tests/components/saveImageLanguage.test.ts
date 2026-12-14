import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mountSaveImagePanel, type SaveImagePanelController } from "@/components/nodes/saveImagePanel.js";
import { setLocale } from "@/composables/useI18n";
import type { ComfyLikeWidget, LGraphNode } from "@/types/comfy";

describe("Save Image panel language", () => {
  let host: HTMLElement;
  let controller: SaveImagePanelController | undefined;

  beforeEach(async () => {
    vi.stubGlobal("ResizeObserver", class {
      observe() {}
      disconnect() {}
    });
    host = document.createElement("div");
    document.body.append(host);
    await setLocale("en");
  });

  afterEach(() => {
    controller?.dispose();
    controller = undefined;
    host.remove();
    vi.unstubAllGlobals();
  });

  it("translates the mounted panel, open dialogs, tooltips and options both ways without editing the graph", async () => {
    const widget = {
      value: JSON.stringify({ folder: "output/Custom folder", preset: "Publish", conflict: "Skip" }),
    } as ComfyLikeWidget;
    const change = vi.fn();
    controller = mountSaveImagePanel(host, { graph: { change } } as unknown as LGraphNode, widget, vi.fn());
    const saved = widget.value;
    change.mockClear();

    const root = host.shadowRoot!;
    const folder = root.querySelector<HTMLInputElement>("#folder")!;
    const preset = root.querySelector<HTMLSelectElement>("#preset")!;
    const conflict = root.querySelector<HTMLSelectElement>("#conflict")!;
    const panel = root.querySelector<HTMLDialogElement>("#panel")!;
    const viewer = root.querySelector<HTMLDialogElement>("#zoom")!;
    const token = root.querySelector<HTMLButtonElement>(".tags .token")!;
    panel.open = true;
    folder.focus();
    expect(panel.getAttribute("aria-label")).toBe("Save Image Settings");
    expect(preset.selectedOptions[0].text).toBe("Publish");

    await setLocale("ru");
    expect(panel.open).toBe(true);
    expect(panel.getAttribute("aria-label")).toBe("Настройки сохранения");
    expect(viewer.getAttribute("aria-label")).toBe("Просмотр изображения");
    expect(root.querySelector("[data-action='fit']")?.textContent?.trim()).toBe("Вписать");
    expect(root.querySelector(".tagPlaceholder")?.textContent).toBe("Запусти граф для предпросмотра");
    expect(preset.selectedOptions[0].text).toBe("Публикация");
    expect(preset.value).toBe("Publish");
    expect(conflict.selectedOptions[0].text).toBe("Пропустить");
    expect(conflict.value).toBe("Skip");
    expect(token.textContent).toContain("Счётчик");
    expect(folder.value).toBe("output/Custom folder");
    expect(root.activeElement).toBe(folder);
    expect(widget.value).toBe(saved);
    expect(change).not.toHaveBeenCalled();

    await setLocale("en");
    expect(panel.getAttribute("aria-label")).toBe("Save Image Settings");
    expect(preset.selectedOptions[0].text).toBe("Publish");
    expect(conflict.selectedOptions[0].text).toBe("Skip");
    expect(token.textContent).toContain("Counter");
    expect(widget.value).toBe(saved);
    expect(change).not.toHaveBeenCalled();
    panel.open = false;
  });

  it("keeps the active preset form and history dialog localized while a user edits", async () => {
    await setLocale("ru");
    controller = mountSaveImagePanel(host, {} as LGraphNode, { value: "{}" } as ComfyLikeWidget, vi.fn());
    const root = host.shadowRoot!;
    const ask = root.querySelector<HTMLDialogElement>("#ask")!;
    const input = root.querySelector<HTMLInputElement>("#presetName")!;
    const logs = root.querySelector<HTMLDialogElement>("#logs")!;
    for (const dialog of [ask, logs]) {
      dialog.showModal = () => { dialog.open = true; };
      dialog.close = () => { dialog.open = false; };
    }

    root.querySelector<HTMLButtonElement>("#store")!.click();
    expect(ask.open).toBe(true);
    expect(root.querySelector("#askTitle")?.textContent).toBe("Сохранить пресет");
    expect(input.placeholder).toBe("Название пресета");
    input.value = "Custom user preset";
    await setLocale("en");
    expect(ask.open).toBe(true);
    expect(root.querySelector("#askTitle")?.textContent).toBe("Save preset");
    expect(input.placeholder).toBe("Preset name");
    expect(input.value).toBe("Custom user preset");
    root.querySelector<HTMLButtonElement>("#no")!.click();
    ask.dispatchEvent(new Event("close"));

    root.querySelector<HTMLButtonElement>("#history")!.click();
    expect(logs.open).toBe(true);
    expect(root.querySelector("#items")?.textContent).toBe("Click Save to add the first frame.");
    await setLocale("ru");
    expect(logs.open).toBe(true);
    expect(root.querySelector("#items")?.textContent).toBe("Нажми «Сохранить», чтобы добавить первый кадр.");
  });
});
