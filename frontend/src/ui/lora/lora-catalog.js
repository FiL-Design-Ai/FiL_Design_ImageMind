import { watchEffect } from "vue";
import { usePanelText } from "@/composables/usePanelText";
import { createModelHoverPreview } from "@/ui/shared/modelHoverPreview";
import { api } from "/scripts/api.js";

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

export function loraPath(name) {
  return name.trim().replaceAll("\\", "/");
}

export function loraFileLabel(name) {
  return loraPath(name).split("/").at(-1).replace(/\.(safetensors|ckpt|pt|pth|bin|onnx|gguf)$/i, "");
}

export function catalogButton(text, className = "") {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = text;
  return button;
}

function folder(name = "", path = "") {
  return { name, path, folders: new Map(), files: [], allFiles: [] };
}

function buildTree(names) {
  const root = folder();
  for (const name of names) {
    const parts = loraPath(name).split("/");
    let parent = root;
    parent.allFiles.push(name);
    for (const part of parts.slice(0, -1)) {
      if (!parent.folders.has(part)) {
        parent.folders.set(part, folder(part, parent.path ? `${parent.path}/${part}` : part));
      }
      parent = parent.folders.get(part);
      parent.allFiles.push(name);
    }
    parent.files.push(name);
  }
  return root;
}

function expandedPaths(tree) {
  return [...tree.folders.values()].flatMap(child => [child.path, ...expandedPaths(child)]);
}

export function mountLoraCatalog(panel, {
  signal, existingPaths, addModels, source = "loras", pathKey = loraPath,
}) {
  const tr = usePanelText();
  const isLora = source === "loras";
  const noun = isLora ? "LoRA" : "model";
  const plural = isLora ? "LoRAs" : "models";
  const targetName = isLora ? "LoRA" : "моделей";
  const selected = new Set();
  const expanded = new Set();
  const foldedSearch = new Set();
  const preview = createModelHoverPreview();
  signal.addEventListener("abort", preview.hide, { once: true });
  const search = document.createElement("input");
  search.type = "search";
  const toggleFolders = catalogButton(tr("Open all", "Раскрыть всё"), "fil-lora-quiet");

  const head = document.createElement("div");
  head.className = "fil-lora-popover-head";
  head.append(search, toggleFolders);

  const list = document.createElement("div");
  list.className = "fil-lora-catalog-list fil-combo-list";
  list.tabIndex = 0;
  list.addEventListener("scroll", preview.hide);
  const status = document.createElement("div");
  status.className = "fil-lora-catalog-status";
  status.setAttribute("role", "status");
  const clear = catalogButton(tr("Clear", "Сбросить"), "fil-lora-quiet");
  const add = catalogButton(tr("Add selected", "Добавить выбранные"), "fil-lora-confirm");
  const foot = document.createElement("div");
  foot.className = "fil-lora-popover-foot";
  foot.append(status, clear, add);
  panel.append(head, list, foot);

  let tree;
  let paths = [];
  let order = [];
  let lastSelected;
  let visibleFiles = [];
  const installed = existingPaths();

  function isInStack(name) {
    return installed.has(pathKey(name));
  }

  function updateSelection() {
    for (const checkbox of list.querySelectorAll("input[type=checkbox]")) {
      checkbox.checked = selected.has(checkbox.value);
    }
    status.textContent = tr(`${selected.size} selected`, `Выбрано: ${selected.size}`);
    clear.disabled = selected.size === 0;
    add.disabled = selected.size === 0;
    add.textContent = selected.size ? tr(`Add ${selected.size} ${selected.size === 1 ? noun : plural}`, `Добавить (${selected.size})`) : tr("Add selected", "Добавить выбранные");
  }

  function selectModel(name, checked, range) {
    const from = visibleFiles.indexOf(lastSelected);
    const to = visibleFiles.indexOf(name);
    const names = range && from >= 0 ? visibleFiles.slice(Math.min(from, to), Math.max(from, to) + 1) : [name];
    for (const file of names) {
      if (isInStack(file)) continue;
      if (checked) selected.add(file);
      else selected.delete(file);
    }
    lastSelected = name;
    updateSelection();
  }

  function modelRow(name, level) {
    visibleFiles.push(name);
    const row = document.createElement("div");
    row.className = "fil-lora-catalog-row fil-combo-option";
    row.style.setProperty("--depth", level);
    row.addEventListener("mouseenter", () => preview.show(source, name, row, panel));
    row.addEventListener("mouseleave", preview.hide);
    const inStack = isInStack(name);
    const label = catalogButton(loraFileLabel(name), "fil-lora-file-label");
    label.title = name;
    label.disabled = inStack;
    label.addEventListener("click", event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey) {
        selectModel(name, !selected.has(name), event.shiftKey);
      } else {
        addModels([name]);
      }
    });
    if (inStack) {
      const badge = document.createElement("span");
      badge.className = "fil-lora-in-stack";
      badge.textContent = isLora ? tr("In stack", "В списке") : tr("In queue", "В очереди");
      row.append(badge);
    } else {
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = name;
      checkbox.setAttribute("aria-label", tr(`Select ${loraPath(name)}`, `Выбрать ${loraPath(name)}`));
      checkbox.addEventListener("click", event => selectModel(name, checkbox.checked, event.shiftKey));
      row.append(checkbox);
    }
    row.append(label);
    return row;
  }

  function render(focusFolder) {
    if (!tree) return;
    preview.hide();
    const query = search.value.trim().toLowerCase();
    const matches = name => loraPath(name).toLowerCase().includes(query);
    const shownPaths = [];
    const isExpanded = path => query ? !foldedSearch.has(path) : expanded.has(path);
    visibleFiles = [];
    const fragment = document.createDocumentFragment();
    let focusTarget;

    function renderFolder(parent, level) {
      for (const child of [...parent.folders.values()].sort((a, b) => collator.compare(a.name, b.name))) {
        if (query && !child.allFiles.some(matches)) continue;
        const row = document.createElement("div");
        row.className = "fil-lora-catalog-row fil-lora-folder fil-combo-option";
        row.style.setProperty("--depth", level);
        const open = isExpanded(child.path);
        const expand = catalogButton(`${open ? "▾" : "▸"}  ${child.name}`, "fil-lora-folder-label");
        expand.setAttribute("aria-label", `${open ? tr("Fold", "Свернуть") : tr("Expand", "Раскрыть")} ${child.path}`);
        expand.setAttribute("aria-expanded", String(open));
        expand.addEventListener("click", () => {
          if (query) {
            if (open) foldedSearch.add(child.path);
            else foldedSearch.delete(child.path);
          } else if (open) expanded.delete(child.path);
          else expanded.add(child.path);
          render(child.path);
        });
        if (child.path === focusFolder) focusTarget = expand;
        const available = child.allFiles.filter(name => !isInStack(name));
        const addFolder = catalogButton(tr(`Add all ${available.length}`, `Добавить все (${available.length})`), "fil-lora-quiet");
        addFolder.title = tr(`Add all available models in ${child.path}, including subfolders`, `Добавить модели из ${child.path}, включая подпапки`);
        addFolder.setAttribute("aria-label", tr(`Add all ${available.length} from ${child.path}`, `Добавить все (${available.length}) из ${child.path}`));
        addFolder.disabled = available.length === 0;
        addFolder.addEventListener("click", () => addModels(available));
        row.append(expand, addFolder);
        fragment.append(row);
        if (open) renderFolder(child, level + 1);
      }
      for (const name of parent.files.filter(matches)) fragment.append(modelRow(name, level));
    }

    renderFolder(tree, 0);
    if (query) {
      for (const name of order.filter(matches)) {
        const parts = loraPath(name).split("/");
        for (let depth = 1; depth < parts.length; depth++) shownPaths.push(parts.slice(0, depth).join("/"));
      }
    } else shownPaths.push(...paths);
    const allOpen = shownPaths.length > 0 && shownPaths.every(isExpanded);
    toggleFolders.textContent = allOpen ? tr("Fold all", "Свернуть всё") : tr("Open all", "Раскрыть всё");
    toggleFolders.disabled = shownPaths.length === 0;
    if (!fragment.childNodes.length) {
      const message = document.createElement("p");
      message.textContent = query ? tr(`No matching ${plural}`, `Нет совпадений`) : tr(`No local ${plural}`, `Нет локальных ${targetName}`);
      fragment.append(message);
    }
    const scrollTop = list.scrollTop;
    list.replaceChildren(fragment);
    list.scrollTop = scrollTop;
    focusTarget?.focus({ preventScroll: true });
    updateSelection();

    toggleFolders.onclick = () => {
      if (query) {
        foldedSearch.clear();
        if (allOpen) for (const path of shownPaths) foldedSearch.add(path);
      } else if (allOpen) expanded.clear();
      else for (const path of paths) expanded.add(path);
      render();
    };
  }

  const applySelection = () => addModels(order.filter(name => selected.has(name)));
  add.addEventListener("click", applySelection);
  clear.addEventListener("click", () => {
    selected.clear();
    lastSelected = undefined;
    updateSelection();
    search.focus();
  });
  search.addEventListener("input", () => {
    foldedSearch.clear();
    lastSelected = undefined;
    list.scrollTop = 0;
    render();
  });
  search.addEventListener("keydown", event => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      list.querySelector("button:not(:disabled), input[type=checkbox]")?.focus();
    }
    if (event.key === "Enter" && selected.size) {
      event.preventDefault();
      applySelection();
    }
  });

  clear.disabled = add.disabled = toggleFolders.disabled = true;
  let failed = false;
  const errorMessage = () => tr(`Could not load ${plural}. Close and reopen to retry.`, "Ошибка загрузки. Закрой и заново открой каталог.");
  const stop = watchEffect(() => {
    search.placeholder = tr(`Search ${plural}…`, `Поиск ${targetName}…`);
    search.setAttribute("aria-label", tr(`Search ${plural}`, `Поиск ${targetName}`));
    list.setAttribute("aria-label", tr("Model folders and files", "Папки и файлы моделей"));
    clear.textContent = tr("Clear", "Сбросить");
    if (tree) render();
    else {
      toggleFolders.textContent = tr("Open all", "Раскрыть всё");
      add.textContent = tr("Add selected", "Добавить выбранные");
      status.textContent = failed ? errorMessage() : tr("Loading models…", "Загрузка моделей…");
    }
  });
  signal.addEventListener("abort", stop, { once: true });
  api.fetchApi(`/fil_design_imagemind/models_list/${source}`, { signal })
    .then(response => {
      if (!response.ok) throw new Error("Model catalog request failed");
      return response.json();
    })
    .then(({ models }) => {
      if (signal.aborted) return;
      if (!Array.isArray(models)) throw new Error("Invalid model catalog");
      // Both lists are line-based; the LoRA stack also uses colon-delimited weights.
      const reserved = isLora ? /[:\r\n]|^\s*#/ : /[\r\n]|^\s*#/;
      const names = models.filter(name => typeof name === "string" && name.trim() && !reserved.test(name));
      const byPath = new Map(names.map(name => [pathKey(name), name]));
      order = [...byPath.values()].sort((a, b) => collator.compare(loraPath(a), loraPath(b)));
      tree = buildTree(order);
      paths = expandedPaths(tree);
      render();
    })
    .catch(() => {
      failed = true;
      if (!signal.aborted) status.textContent = errorMessage();
    });

  return search;
}
