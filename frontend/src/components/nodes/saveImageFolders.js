import styles from "./saveImageFolders.css?inline";

export const output = "output";
const folderIcon = '<i>folder</i>';

export function rootOptions(select, roots, value, label) {
  const options = roots.map(root => {
    const name = root.id === output ? label("ComfyUI output") : root.label;
    const drive = /^[a-z]:/i.exec(root.path)?.[0];
    const option = new Option(drive ? name + " · " + drive : name, root.id);
    option.title = root.path;
    return option;
  });
  if (!roots.some(root => root.id === value)) {
    options.push(new Option(value + " · " + label("Unavailable"), value));
  }
  select.replaceChildren(...options);
  select.value = value;
  select.title = roots.find(root => root.id === value)?.path || "";
}

export const folderPickerMarkup = `<style>${styles}</style>
<dialog id="folderPicker" aria-labelledby="folderPickerTitle">
  <header>
    <strong class="line" id="folderPickerTitle">${folderIcon}<span data-si-text>Choose output folder</span></strong>
    <button type="button" class="flat" data-close aria-label="Close" data-si-attrs="aria-label">✕</button>
  </header>
  <div class="folder-picker-body">
    <label class="folder-picker-root" id="pickerRootField" hidden>
      <span data-si-text>Save root</span>
      <select id="pickerRoot"></select>
    </label>
    <form class="folder-picker-path">
      <label for="pickerAddress" data-si-text>Folder path</label>
      <div class="row"><input id="pickerAddress" maxlength="1200" autocomplete="off" spellcheck="false">
      <button data-si-text>Go</button></div>
    </form>
    <nav id="pickerCrumbs" aria-label="Current folder" data-si-attrs="aria-label"></nav>
    <div class="row folder-picker-tools">
      <input id="pickerFilter" type="search" placeholder="Filter folders" aria-label="Filter folders" data-si-attrs="placeholder aria-label">
      <button type="button" id="pickerNew"><span aria-hidden="true">+</span><span data-si-text>New folder</span></button>
    </div>
    <form id="pickerCreate" class="row" hidden>
      <input id="pickerName" maxlength="240" placeholder="Folder name" aria-label="Folder name" data-si-attrs="placeholder aria-label" required>
      <button data-si-text>Create</button>
      <button type="button" id="pickerCancelCreate" aria-label="Cancel" data-si-attrs="aria-label">✕</button>
    </form>
    <div class="folder-picker-list" id="pickerList" role="group" aria-label="Folders" data-si-attrs="aria-label"></div>
    <p id="pickerStatus" role="status" hidden></p>
  </div>
  <footer>
    <div class="folder-picker-target">
      <span data-si-text>Save destination</span>
      <strong id="pickerDestination"></strong>
    </div>
    <button type="button" data-close><span data-si-text>Cancel</span></button>
    <button type="button" class="primary" id="pickerApply"><span data-si-text>Use folder</span></button>
  </footer>
</dialog>`;

export function setupFolderPicker(root, label, request, apply) {
  const id = key => root.getElementById(key);
  const dialog = id("folderPicker");
  const address = id("pickerAddress");
  const filter = id("pickerFilter");
  const create = id("pickerCreate");
  const name = id("pickerName");
  const list = id("pickerList");
  const status = id("pickerStatus");
  const crumbs = id("pickerCrumbs");
  const destination = id("pickerDestination");
  const rootSelect = id("pickerRoot");
  const rootField = id("pickerRootField");
  const select = id("pickerApply");
  const newFolder = id("pickerNew");
  const pathForm = address.form;
  const go = pathForm.querySelector("button");
  const createSubmit = create.querySelector("button");
  const listings = new Map();
  const expanded = new Set();
  let current;
  let pending = false;
  let error = "";
  let session = 0;
  let allowed = [];
  let selectedRoot = output;
  let knownFolders;

  const ancestor = path => path.slice(0, path.lastIndexOf("/"));
  const leaf = path => path.slice(path.lastIndexOf("/") + 1);
  function absolute() {
    if (current.folder === output) return current.root;
    const separator = current.root.includes("\\") ? "\\" : "/";
    const child = current.folder.split("/").slice(1).join(separator);
    return current.root.replace(/[\\/]+$/, "") + separator + child;
  }

  function button(text, action) {
    const element = dialog.ownerDocument.createElement("button");
    element.type = "button";
    element.textContent = text;
    element.disabled = pending;
    element.addEventListener("click", action);
    return element;
  }

  function renderFolders() {
    const query = filter.value.trim().toLocaleLowerCase();
    const rows = dialog.ownerDocument.createDocumentFragment();
    let matches = 0;
    function renderChildren(parent, depth) {
      for (const child of listings.get(parent) ?? []) {
        const path = parent + "/" + child;
        const open = expanded.has(path);
        const matchesFilter = !query || child.toLocaleLowerCase().includes(query);
        if (matchesFilter) {
          matches++;
          const row = dialog.ownerDocument.createElement("div");
          row.className = "folder-picker-row";
          row.style.setProperty("--folder-depth", depth);
          const toggle = button(open ? "▾" : "▸", () => {
            if (open) {
              expanded.delete(path);
              renderFolders();
              focusRow(path, "toggle");
            } else {
              navigate(path, "toggle");
            }
          });
          toggle.className = "folder-picker-toggle flat";
          toggle.setAttribute("aria-label", `${label(open ? "Collapse" : "Expand")} ${child}`);
          toggle.setAttribute("aria-expanded", String(open));
          toggle.dataset.folderToggle = path;
          toggle.disabled ||= listings.has(path) && listings.get(path).length === 0;
          const choose = button(child, () => navigate(path, "row"));
          choose.className = "folder-picker-row-name flat";
          choose.dataset.folderRow = path;
          if (current?.folder === path) choose.setAttribute("aria-current", "location");
          const icon = dialog.querySelector("header svg")?.cloneNode(true);
          if (icon) choose.prepend(icon);
          row.append(toggle, choose);
          rows.append(row);
        }
        if (open) renderChildren(path, depth + 1);
      }
    }
    renderChildren(output, 0);
    if (!matches && current) {
      const empty = dialog.ownerDocument.createElement("p");
      empty.className = "folder-picker-empty";
      empty.textContent = label(query ? "No matching folders" : "No subfolders");
      rows.append(empty);
    }
    list.replaceChildren(rows);
  }

  function focusRow(path, kind) {
    const attribute = kind === "toggle" ? "folderToggle" : "folderRow";
    const buttons = list.querySelectorAll(kind === "toggle" ? "[data-folder-toggle]" : "[data-folder-row]");
    const target = Array.from(buttons).find(element => element.dataset[attribute] === path);
    if (target && !target.disabled) target.focus();
    else filter.focus();
  }

  function render() {
    rootField.hidden = allowed.length < 2 && selectedRoot === output;
    rootSelect.disabled = pending;
    filter.disabled = !current;
    createSubmit.disabled = pending;
    dialog.setAttribute("aria-busy", String(pending));
    status.hidden = !pending && !error;
    status.classList.toggle("folder-picker-error", Boolean(error));
    status.textContent = label(error || "Loading…");
    renderAddress();
    crumbs.replaceChildren();
    if (current) {
      let path = "";
      for (const part of current.folder.split("/")) {
        path = path ? path + "/" + part : part;
        const target = path;
        const crumb = button(target === output && selectedRoot !== output
          ? allowed.find(root => root.id === selectedRoot)?.label || selectedRoot
          : part, async () => {
          await navigate(target);
          if (dialog.open) address.focus();
        });
        if (target === current.folder) crumb.setAttribute("aria-current", "location");
        crumbs.append(crumb);
      }
    }
    renderFolders();
  }

  function renderAddress() {
    const path = address.value.trim();
    select.disabled = pending || !current || !path;
    newFolder.disabled = pending || !current || path !== absolute();
    go.disabled = pending || !path;
    const rootLabel = allowed.find(root => root.id === selectedRoot)?.label || selectedRoot;
    destination.textContent = current && path
      ? (path === absolute() ? rootLabel + current.folder.slice(output.length) : path)
      : "—";
    destination.title = current ? path : "";
  }

  function remember(data) {
    listings.set(data.folder, data.folders);
    for (let path = data.folder; path.startsWith(output + "/"); path = ancestor(path)) {
      const parent = ancestor(path);
      const children = listings.get(parent) ?? [];
      if (!children.includes(leaf(path))) listings.set(parent, [...children, leaf(path)]);
      expanded.add(path);
    }
  }

  async function load(payload, { confirm = false, focus, hydrate = false } = {}) {
    if (pending) return;
    const active = session;
    const rootId = selectedRoot;
    const scopedRequest = async payload => {
      const data = await request(rootId === output ? payload : { ...payload, root: rootId });
      if (typeof data?.folder !== "string" ||
          (data.folder !== output && !data.folder.startsWith(output + "/")) ||
          typeof data.root !== "string" || !Array.isArray(data.folders)) {
        throw new Error("Could not access the output folder.");
      }
      return data;
    };
    pending = true;
    error = "";
    render();
    try {
      const data = await scopedRequest(payload);
      if (active !== session || !dialog.open) return;
      if (confirm) {
        apply(data.folder, rootId);
        dialog.close();
        return;
      }
      current = data;
      remember(data);
      address.value = absolute();
      if (payload.name) {
        create.hidden = true;
        filter.value = "";
      }
      if ((hydrate || data.folder !== payload.folder) && data.folder !== output) {
        const parents = [];
        for (let path = ancestor(data.folder); path; path = ancestor(path)) parents.push(path);
        const results = await Promise.allSettled(parents.map(folder => scopedRequest({ folder })));
        if (active !== session || !dialog.open) return;
        for (const result of results) if (result.status === "fulfilled") remember(result.value);
      }
    } catch (failure) {
      if (active !== session || !dialog.open) return;
      error = failure.message;
    } finally {
      if (active === session && dialog.open) {
        pending = false;
        render();
        if (focus) focusRow(current?.folder, focus);
        if (payload.name) (error ? name : address).focus();
      }
    }
  }

  function navigate(folder, focus) {
    create.hidden = true;
    filter.value = "";
    return load({ folder }, { focus });
  }

  pathForm.onsubmit = event => {
    event.preventDefault();
    navigate(address.value.trim());
  };
  address.oninput = () => {
    error = "";
    create.hidden = true;
    renderAddress();
    status.hidden = !pending;
  };
  filter.oninput = renderFolders;
  dialog.addEventListener("keydown", event => {
    event.stopPropagation();
    if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
    }
  });
  newFolder.onclick = () => {
    create.hidden = !create.hidden;
    if (!create.hidden) {
      name.value = "";
      name.focus();
    }
  };
  id("pickerCancelCreate").onclick = () => {
    create.hidden = true;
    newFolder.focus();
  };
  create.onsubmit = event => {
    event.preventDefault();
    if (current && !newFolder.disabled) load({ folder: current.folder, name: name.value });
  };
  select.onclick = () => load({ folder: address.value.trim() }, { confirm: true });

  function showRoot(rootId, folder) {
    selectedRoot = rootId;
    current = undefined;
    listings.clear();
    expanded.clear();
    address.value = folder || output;
    filter.value = "";
    create.hidden = true;
    rootOptions(rootSelect, allowed, selectedRoot, label);
    load({ folder, initial: true }, { hydrate: true });
  }

  rootSelect.onchange = () => {
    if (current) knownFolders.set(selectedRoot, current.folder);
    showRoot(rootSelect.value, knownFolders.get(rootSelect.value) || output);
  };

  return {
    open(value, rootId, roots, recentFolders) {
      if (dialog.open) return;
      session++;
      pending = false;
      allowed = roots;
      knownFolders = new Map(recentFolders);
      dialog.showModal();
      showRoot(rootId, value);
      address.focus();
    },
    refreshLanguage() {
      if (dialog.open) {
        rootOptions(rootSelect, allowed, selectedRoot, label);
        render();
      }
    },
  };
}
