import { inputConnected, inputLinkId } from "@/nodes2/graphAccess";
// Keep Comfy's actual input elements, including drag, reconnect and type checks.
// Same layout API as the Dataset Forge dock, without requiring that extension.
let bridge;
async function chunk(prefix) {
  const url = performance.getEntriesByType("resource").map(e => new URL(e.name))
    .find(u => u.origin === location.origin && u.pathname.startsWith("/assets/" + prefix + "-"));
  return url ? import(/* @vite-ignore */ url.href) : {};
}
const advanced = ["final_width","final_height","upscale_method","zero_negative_stage2"];
function stageTargets(panel,node) {
    const linked = node.inputs.filter(s=>inputConnected(node, s)).map(s=>s.name);
    panel.toggleAttribute("data-stack-stages",linked.some(k=>/^stage2_(steps|cfg|sampler_name|scheduler)$/.test(k)));
    panel.toggleAttribute("data-stack-extra",linked.includes("final_height"));
    panel.toggleAttribute("data-stack-mode",linked.includes("settings_mode"));
    const parked = advanced.filter(k=>linked.includes(k));
    const summary = panel.querySelector(".summary");
    const closed = !panel.querySelector(".fold.open");
    summary.style.minHeight = closed && parked.length>1 ? parked.length*20+"px" : "";
    return (slot) => {
      const name = slot.name;
      const field = panel.querySelector(name === "settings_mode" ? ".seg" : '[data-field="'+CSS.escape(name)+'"]');
      if (!field) return;
      const target = name === "seed" ? panel.querySelector(".fields")
        : name === "handoff_percent" ? panel.querySelector(".handoff .row")
        : name === "settings_mode" ? field : field.closest(".fil-w-numfield,label,.row,footer") || field;
      const folded = advanced.includes(name) && !panel.querySelector(".fold.open");
      const inactive = name === "auto_profile" && !!field.closest("[hidden]");
      const anchor = folded ? panel.querySelector(".summary") : inactive ? panel.querySelector(".handoff .row") : target;
      const fixed = inputConnected(node, slot) || /^(seed|handoff_percent|stage[12]_(steps|cfg))$/.test(name);
      const dy = folded ? (parked.indexOf(name) - (parked.length-1)/2)*20 : inactive ? 23 : 0;
      return {anchor,target,dy,fixed,hidden:(folded || inactive) && !fixed};
    };
}
const edgePorts = new Set(["FiLNoiseControl", "FiLKrea2TiledDiffusion", "FiLEditEncoder", "FiLUpscaleSimple", "FiLUpscaleTileCalc"]);
// The Vue controls expose schema keys through useWidgetSockets. Follow the
// rendered field, irrespective of the language, zoom or section order.
function fieldTargets(panel, node, names) {
  const fields = new Map();
  for (const el of panel.querySelectorAll("[data-fil-field]")) {
    if (el.closest("[inert]")) continue;
    const box = el.offsetHeight ? el : el.firstElementChild;
    if (box?.offsetHeight) fields.set(el.dataset.filField, box);
  }
  const advanced = node.type === "FiLKSampler" && panel.querySelector(".fil-ks-root .fil-w-section");
  const parked = advanced ? node.inputs.filter(s => names.includes(s.name) && !fields.has(s.name) && inputConnected(node,s)) : [];
  if (advanced) {
    const height = parked.length > 1 ? parked.length * 20 + "px" : "";
    if (advanced.style.minHeight !== height) advanced.style.minHeight = height;
  }
  return slot => {
    if (!names.includes(slot.name)) return;
    const field = fields.get(slot.name);
    if (field) return {anchor:field,target:field,fixed:true,hidden:false,dy:0};
    // A conditional control (for example Color Wizard saturation) only
    // needs a standalone row while it has a live wire and no visible field.
    if (!advanced) return inputConnected(node,slot) ? undefined :
      {anchor:panel,target:panel,fixed:false,hidden:true,dy:0};
    const i = parked.indexOf(slot);
    return {anchor:advanced,target:advanced,fixed:i>=0,hidden:i<0,dy:i<0 ? 0 : (i-(parked.length-1)/2)*20};
  };
}
export function dockStagePorts(frame, node, canvas, names = null) {
  const ports = new Map();
  let dirty = true, stopped = false, unsubscribe;
  const invalidate = () => { dirty = true; };
  // A restored Color Wizard can mount its conditional controls before
  // LiteGraph resumes canvas updates. Publish the anchors in that same layout.
  let eagerStore, unsubscribeGeometry;
  function measureFields() {
    invalidate();
    if (eagerStore && !stopped) layout(eagerStore);
  }
  // Vue can finish laying out the field rows after the frame has already
  // reached its final size. Refresh once after the row change, even on an idle canvas.
  let settledFrame;
  function settleRows() {
    cancelAnimationFrame(settledFrame);
    settledFrame = requestAnimationFrame(() => {
      if (!stopped) measureFields();
    });
  }
  const observer = new ResizeObserver(measureFields);
  observer.observe(frame);
  const visibility = new MutationObserver(sync);
  visibility.observe(frame,{subtree:true,attributes:true,attributeFilter:["aria-expanded","hidden","inert","data-fil-field"]});
  function release(row) {
    delete row.dataset.stageSocket;
    delete row.dataset.stageVisible;
    delete row.dataset.stageHover;
    delete row.dataset.stageParked;
    row.style.removeProperty("--port-x");
    row.style.removeProperty("--port-y");
    row.removeAttribute("title");
    ports.delete(row);
  }
  function sync(changes) {
    let changed = !!changes;
    const panel = names ? frame : frame.querySelector("[data-fil-stage-panel]");
    if (!panel) return;
    const resolve = names ? fieldTargets(panel,node,names) : stageTargets(panel,node);
    const current = new Set();
    for (const el of frame.querySelectorAll("[data-slot-key]")) {
      const index = Number(el.dataset.slotKey.match(/-in-(\d+)$/)?.[1]);
      const slot = node.inputs[index];
      if (!slot?.widget) continue;
      const name = slot.name;
      const row = el.closest('[data-part="widget-row"],[data-part="socket-row"],.lg-node-widget');
      if (names && !names.includes(name)) continue;
      const placement = resolve(slot);
      if (names && row) {
        if (placement) delete row.dataset.filUiPreviewWireRow;
        else {
          const label = slot.localized_name || slot.label || name;
          if (row.dataset.filUiPreviewWireRow !== label) row.dataset.filUiPreviewWireRow = label;
        }
      }
      if (!row || !placement) continue;
      current.add(row);
      const title = slot.localized_name || slot.label || name;
      if (row.title !== title) row.title = title;
      const prior = ports.get(row);
      if (prior && prior.name === name && prior.index === index &&
          prior.anchor === placement.anchor && prior.target === placement.target &&
          prior.fixed === placement.fixed && prior.hidden === placement.hidden && prior.dy === placement.dy) continue;
      changed = true;
      if (row.dataset.stageSocket !== name) row.dataset.stageSocket = name;
      row.toggleAttribute("data-stage-visible",placement.fixed);
      row.toggleAttribute("data-stage-parked",placement.hidden);
      ports.set(row,{name,index,...placement});
    }
    for (const row of ports.keys()) if (!current.has(row)) {
      release(row);
      changed = true;
    }
    if (changed) {
      measureFields();
      if (edgePorts.has(node.type)) settleRows();
    }
  }
  function layout(store) {
    if (!frame.isConnected || node.collapsed || !node.graph) return;
    const rect = dirty && frame.getBoundingClientRect();
    const scale = dirty && rect.width / frame.offsetWidth;
    if (dirty && !scale) return;
    // Finish geometry reads before writing any CSS. Alternating reads and
    // writes makes Chromium lay out the graph repeatedly on the first zoom.
    if (dirty) {
      for (const p of ports.values()) {
        const box = p.anchor.getBoundingClientRect();
        const card = p.anchor.closest(".stage");
        const left = ((card ? card.getBoundingClientRect() : box).left - rect.left) / scale;
        p.x = !edgePorts.has(node.type) && left > 80 ? left-5 : 0;
        p.y = ((box.top+box.bottom)/2-rect.top)/scale+p.dy;
      }
    }
    let moved = false;
    for (const [row,p] of ports) {
      if (dirty) {
        row.style.setProperty("--port-x",p.x+"px");
        row.style.setProperty("--port-y",p.y+"px");
      }
      const a = store.derivedSlotAnchorOf(node.graph.rootGraph.id,node.id,p.index,"input");
      if (!a) continue;
      const y = p.y - LiteGraph.NODE_TITLE_HEIGHT;
      if (Math.abs(a.y-y)<.1 && Math.abs(a.x-p.x)<.1) continue;
      a.x=p.x; a.y=y;
      moved=true;
    }
    dirty=false;
    if (moved) canvas.setDirty(true,true);
  }
  function hover(e) {
    for (const [row,p] of ports) {
      const on = !row.hasAttribute("data-stage-parked") && (p.target.contains(e.target) || row.contains(e.target));
      row.toggleAttribute("data-stage-hover",on);
    }
  }
  frame.addEventListener("pointerover",hover);
  frame.addEventListener("pointerleave",hover);
  bridge ??= Promise.all([chunk("graphTraversalUtil"),chunk("litegraph")]);
  bridge.then(([layoutApi,canvasApi])=>{
    if (stopped) return;
    const store = Object.values(layoutApi).find(v=>typeof v?.derivedSlotAnchorOf==="function");
    const onFrame = Object.values(canvasApi).find(v=>typeof v==="function" && v.name==="onCanvasFrame");
    if (store && edgePorts.has(node.type)) {
      eagerStore = store;
      settleRows();
    }
    if (store && node.type === "FiLColorWizard") {
      eagerStore = store;
      // Vue replaces the derived anchors after restoring the widget rows.
      // Reapply our cached coordinates after that geometry update.
      unsubscribeGeometry = store.onGeometryChange?.(() => queueMicrotask(() => {
        if (!stopped) layout(store);
      }));
      measureFields();
    }
    if (store && onFrame) unsubscribe=onFrame(canvas,"update",()=>layout(store));
  });
  return {sync,dispose(){
    stopped=true;
    cancelAnimationFrame(settledFrame);
    unsubscribe?.();
    unsubscribeGeometry?.();
    observer.disconnect();
    visibility.disconnect();
    frame.removeEventListener("pointerover",hover);
    frame.removeEventListener("pointerleave",hover);
    for(const row of ports.keys()) release(row);
    if (names) for (const row of frame.querySelectorAll("[data-fil-ui-preview-wire-row]")) delete row.dataset.filUiPreviewWireRow;
  }};
}

// Classic measures native sockets during arrange. The HTML panel obscures
// inner dots, so paint them on the panel while retaining LiteGraph hit tests.
export function classicStagePorts(node,host,canvas,names=null) {
  const panel=names ? host : host.querySelector("[data-fil-stage-panel]");
  if (!panel) return;
  const entries=[];
  const silentDraw=()=>{};
  const dirty=()=>canvas.setDirty(true,true);
  const oldHit=node.getSlotInPosition;
  const events=new AbortController();
  const options={signal:events.signal};
  const palette=getComputedStyle(canvas.canvas);
  for (const [index,slot] of node.inputs.entries()) {
    if (!slot.widget || (names && !names.includes(slot.name))) continue;
    const dot=document.createElement("span");
    dot.dataset.stageDot=slot.name;
    dot.title=slot.localized_name || slot.label || slot.name;
    dot.style.cssText="position:absolute;left:0;top:0;width:8px;height:8px;transform:translate(-50%,-50%);border-radius:50%;background:#aaa;z-index:10;pointer-events:none;transition:opacity .15s";
    dot.style.background=slot.color_on || palette.getPropertyValue("--color-datatype-"+slot.type).trim() || "#aaa";
    host.append(dot);
    const original={pos:slot.pos,alwaysVisible:slot.alwaysVisible,_filLabelledByPanel:slot._filLabelledByPanel,draw:slot.draw};
    slot._filLabelledByPanel=true;
    slot.draw=()=>{};
    entries.push({dot,slot,index,original});
  }
  function refresh() {
    const resolve=names ? fieldTargets(panel,node,names) : stageTargets(panel,node);
    for(const entry of entries) {
      entry.placement=resolve(entry.slot);
      if (names) {
        const hidden = !entry.placement || entry.placement.hidden;
        if (entry.dot.hidden !== hidden) entry.dot.hidden = hidden;
      }
      entry.dot.style.opacity=entry.placement?.fixed ? "1" : "0";
    }
    dirty();
  }
  const observer=new MutationObserver(refresh);
  observer.observe(panel,names ? {subtree:true,childList:true,attributes:true,attributeFilter:["aria-expanded","hidden","inert","data-fil-field"]} :
    {subtree:true,attributes:true,attributeFilter:["aria-expanded","hidden"]});
  // Classic hides offscreen DOM widgets. Fields measured there have zero
  // height, so resolve their anchors again when the panel becomes visible.
  const resize=new ResizeObserver(names ? refresh : dirty);
  resize.observe(panel);
  let hovered=false;
  const move=e=>{
    const bounds=host.getBoundingClientRect();
    const inside=e.clientX>=bounds.left-22 && e.clientX<=bounds.right &&
      e.clientY>=bounds.top && e.clientY<=bounds.bottom;
    if(!inside && !hovered) return;
    hovered=inside;
    for(const entry of entries){
      const p=entry.placement;
      if (!p || p.hidden || p.fixed) continue;
      const box=entry.dot.getBoundingClientRect();
      const near=Math.abs(e.clientX-box.x-box.width/2)<15 && Math.abs(e.clientY-box.y-box.height/2)<10;
      entry.dot.style.opacity=inside && (p.target.contains(e.target)||near)?"1":"0";
    }
  };
  document.addEventListener("pointermove",move,options);
  let links;
  refresh();
  node.getSlotInPosition=function(x,y,...args){
    if (!node.collapsed) for(const {slot,index,placement} of entries){
      if(!placement || placement.hidden || !slot.pos) continue;
      const pos=this.getInputPos(index);
      if(Math.abs(x-pos[0])<9 && Math.abs(y-pos[1])<10)
        return {input:slot,slot:index,link_pos:pos};
    }
    const hit=oldHit.call(this,x,y,...args);
    return hit?.input && entries.some(e=>e.slot===hit.input && e.placement?.hidden) ? null : hit;
  };
  return {
    placed(slot){return entries.some(e => e.slot === slot && e.placement);},
    arrange(){
      const signature=entries.map(e=>inputLinkId(node, e.index)).join(",");
      if(links!==signature){links=signature;refresh();}
      const ds=canvas.ds;
      if(!ds?.scale || !host.offsetHeight || node.collapsed) return;
      const area=canvas.canvas.getBoundingClientRect();
      const left=area.left+(node.pos[0]+ds.offset[0])*ds.scale;
      const top=area.top+(node.pos[1]+ds.offset[1])*ds.scale;
      const origin=(host.offsetParent || host).getBoundingClientRect();
      // Measure every anchor before changing the DOM. Pan offsets cancel in
      // local coordinates, apart from subpixel rounding in the browser.
      const positions=[];
      for(const entry of entries){
        const {slot,index,placement:p,original}=entry;
        if(!p) { if (names) slot.draw = original.draw; continue; }
        if(names) slot.draw = silentDraw;
        const box=p.anchor.getBoundingClientRect();
        const card=p.anchor.closest(".stage");
        const start=((card ? card.getBoundingClientRect() : box).left-left)/ds.scale;
        const x=!edgePorts.has(node.type) && start>80 ? start-5 : 0;
        const y=((box.top+box.bottom)/2-top)/ds.scale+p.dy;
        slot.alwaysVisible=!p.hidden;
        slot.pos=[x,y];
        node._measureSlot(slot,index,true);
        positions.push([entry,x+(left-origin.left)/ds.scale,y+(top-origin.top)/ds.scale]);
      }
      for(const [entry,x,y] of positions){
        const {dot,placement:p}=entry;
        if(dot.hidden!==p.hidden) dot.hidden=p.hidden;
        if(Math.abs(entry.x-x)<0.02 && Math.abs(entry.y-y)<0.02) continue;
        entry.x=x;
        entry.y=y;
        dot.style.translate=x+"px "+y+"px";
      }
    },
    dispose(){
      events.abort();observer.disconnect();resize.disconnect();
      node.getSlotInPosition=oldHit;
      for(const {dot,slot,original} of entries){dot.remove();Object.assign(slot,original);}
    }
  };
}
