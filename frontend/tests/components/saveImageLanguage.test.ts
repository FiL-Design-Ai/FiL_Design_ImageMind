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

  it("browses and filters output, creates folders, and commits only a validated destination", async () => {
    const folders = new Map([
      ["output", ["Original", "Chosen folder"]],
      ["output/Original", []],
      ["output/Chosen folder", []],
    ]);
    const fetch = vi.fn(async (url: string, options?: RequestInit) => {
      if (!url.endsWith("/folders")) return Response.json({});
      const { folder, name } = JSON.parse(String(options?.body));
      const path = folder.replace(/^D:\\Outputs/, "output").replaceAll("\\", "/");
      if (!folders.has(path)) {
        return Response.json({ error: "Select a folder inside the configured ComfyUI output directory." }, { status: 400 });
      }
      if (name) {
        const child = path + "/" + name;
        folders.get(path)!.push(name);
        folders.set(child, []);
        return Response.json({ folder: child, root: "D:\\Outputs", folders: [] });
      }
      return Response.json({ folder: path, root: "D:\\Outputs", folders: folders.get(path) });
    });
    vi.stubGlobal("api", { fetchApi: fetch });
    const widget = { value: JSON.stringify({ folder: "output/Original" }) } as ComfyLikeWidget;
    controller = mountSaveImagePanel(host, {} as LGraphNode, widget, vi.fn());
    const root = host.shadowRoot!;
    const button = root.querySelector<HTMLButtonElement>("#browse")!;
    const folder = root.querySelector<HTMLInputElement>("#folder")!;
    const dialog = root.querySelector<HTMLDialogElement>("#folderPicker")!;
    const address = root.querySelector<HTMLInputElement>("#pickerAddress")!;
    const filter = root.querySelector<HTMLInputElement>("#pickerFilter")!;
    const apply = root.querySelector<HTMLButtonElement>("#pickerApply")!;
    dialog.showModal = () => { dialog.open = true; };
    dialog.close = () => { dialog.open = false; };

    button.click();
    await vi.waitFor(() => expect(apply.disabled).toBe(false));
    expect(fetch).toHaveBeenCalledWith(
      expect.stringMatching(/\/folders$/),
      expect.objectContaining({ method: "POST", body: JSON.stringify({ folder: "output/Original", initial: true }) }),
    );
    filter.value = "chosen";
    filter.dispatchEvent(new Event("input"));
    expect(root.querySelectorAll("[data-folder-row]")).toHaveLength(1);
    root.querySelector<HTMLButtonElement>("[data-folder-row]")!.click();
    await vi.waitFor(() => expect(address.value).toBe("D:\\Outputs\\Chosen folder"));
    root.querySelector<HTMLButtonElement>("#pickerNew")!.click();
    root.querySelector<HTMLInputElement>("#pickerName")!.value = "Кадры";
    root.querySelector("#pickerCreate")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(address.value).toBe("D:\\Outputs\\Chosen folder\\Кадры"));
    expect(folder.value).toBe("output/Original");
    address.value = "C:\\Outside";
    apply.click();
    await vi.waitFor(() => expect(root.querySelector("#pickerStatus")?.textContent).toContain("inside"));
    await setLocale("ru");
    expect(apply.textContent).toBe("Использовать папку");
    expect(folder.value).toBe("output/Original");
    address.value = "D:\\Outputs\\Chosen folder\\Кадры";
    apply.click();
    await vi.waitFor(() => expect(dialog.open).toBe(false));
    expect(folder.value).toBe("output/Chosen folder/Кадры");
    expect(JSON.parse(String(widget.value)).folder).toBe(folder.value);
    button.click();
    address.value = "output";
    root.querySelector<HTMLButtonElement>("#folderPicker footer [data-close]")!.click();
    expect(dialog.open).toBe(false);
    expect(folder.value).toBe("output/Chosen folder/Кадры");
  });

  it("switches only between configured roots and restores the root saved in a workflow", async () => {
    const fetch = vi.fn(async (url: string, options?: RequestInit) => {
      if (url.endsWith("/roots")) return Response.json({ roots: [
        { id: "output", label: "output", path: "D:\\Outputs" },
        { id: "archive", label: "archive", path: "F:\\Images" },
      ] });
      if (url.endsWith("/save")) return Response.json({ status: "saved", path: "Original/image.png", bytes: 42 });
      if (!url.endsWith("/folders")) return Response.json({ formats: ["PNG"] });
      const { folder, root = "output" } = JSON.parse(String(options?.body));
      const base = root === "archive" ? "F:\\Images" : "D:\\Outputs";
      const canonical = folder.startsWith(base) ? "output" + folder.slice(base.length).replaceAll("\\", "/") : folder;
      return Response.json({ folder: canonical, root: base, folders: [] });
    });
    vi.stubGlobal("api", { fetchApi: fetch });
    const widget = { value: JSON.stringify({ folder: "output/Original" }) } as ComfyLikeWidget;
    controller = mountSaveImagePanel(host, {} as LGraphNode, widget, vi.fn());
    const root = host.shadowRoot!;
    const selector = root.querySelector<HTMLSelectElement>("#saveRoot")!;
    const folder = root.querySelector<HTMLInputElement>("#folder")!;
    const dialog = root.querySelector<HTMLDialogElement>("#folderPicker")!;
    const address = root.querySelector<HTMLInputElement>("#pickerAddress")!;
    const pickerRoot = root.querySelector<HTMLSelectElement>("#pickerRoot")!;
    const apply = root.querySelector<HTMLButtonElement>("#pickerApply")!;
    const browse = root.querySelector<HTMLButtonElement>("#browse")!;
    const changeRoot = (select: HTMLSelectElement, value: string) => {
      select.value = value;
      select.dispatchEvent(new Event("change"));
    };
    dialog.showModal = () => { dialog.open = true; };
    dialog.close = () => { dialog.open = false; };

    await vi.waitFor(() => expect(selector.options).toHaveLength(2));
    expect(selector.value).toBe("output");
    browse.click();
    await vi.waitFor(() => expect(pickerRoot.disabled).toBe(false));
    changeRoot(pickerRoot, "archive");
    await vi.waitFor(() => expect(address.value).toBe("F:\\Images"));
    root.querySelector<HTMLButtonElement>("#folderPicker footer [data-close]")!.click();
    expect(selector.value).toBe("output");
    expect(folder.value).toBe("output/Original");

    browse.click();
    await vi.waitFor(() => expect(pickerRoot.disabled).toBe(false));
    changeRoot(pickerRoot, "archive");
    await vi.waitFor(() => expect(apply.disabled).toBe(false));
    apply.click();
    await vi.waitFor(() => expect(dialog.open).toBe(false));
    expect(selector.value).toBe("archive");
    expect(JSON.parse(String(widget.value))).toMatchObject({ root: "archive", folder: "output" });
    expect(root.querySelector("#resolved")?.textContent).toContain("F:/Images/");
    expect(fetch).toHaveBeenCalledWith(
      expect.stringMatching(/\/folders$/),
      expect.objectContaining({ body: JSON.stringify({ folder: "F:\\Images", root: "archive" }) }),
    );
    const saved = widget.value;
    controller.results([{ token: "archive-preview", filename: "image.png", type: "temp", root_id: "archive", path: "image.png", status: "saved", bytes: 42 }]);
    changeRoot(selector, "output");
    expect(folder.value).toBe("output/Original");
    expect(JSON.parse(String(widget.value)).root).toBeUndefined();
    root.querySelector<HTMLButtonElement>("#save")!.click();
    await vi.waitFor(() => {
      const request = fetch.mock.calls.find(([url]) => url.endsWith("/save"));
      expect(JSON.parse(String(request?.[1]?.body)).settings).toMatchObject({ root: "output", folder: "output/Original" });
    });
    widget.value = saved;
    controller.loadState();
    expect(selector.value).toBe("archive");
    expect(folder.value).toBe("output");

    widget.value = JSON.stringify({ root: "removed", folder: "output/Keep" });
    controller.loadState();
    expect(selector.value).toBe("removed");
    expect(selector.selectedOptions[0].textContent).toContain("Unavailable");
    expect(JSON.parse(String(widget.value)).root).toBe("removed");
  });
});
