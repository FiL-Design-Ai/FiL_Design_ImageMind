<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from "vue";
import { ROUTE_PREFIX } from "@/constants/brand";
import type { Preferences } from "./settings.js";
const props = defineProps<{name:string;index:number;mode?:string;prefs:Pick<Preferences,"numbers"|"zoom"|"zoomSize">}>();
const failed = ref(false);
const open = ref(false);
const pos = ref<Record<string,string>>({});
const src = computed(()=>ROUTE_PREFIX+"/model_preview/"+(props.mode ?? "loras")+"?path="+encodeURIComponent(props.name.replaceAll("\\","/")));
function close(){open.value=false;window.removeEventListener("keydown",key,true)}
function key(e:KeyboardEvent){if(e.key==="Escape"){e.stopImmediatePropagation();close()}}
function show(event:MouseEvent,mode:string){
  if (props.prefs.zoom!==mode||failed.value||!props.name) return;
  const r=(event.currentTarget as HTMLElement).getBoundingClientRect();
  const size=Math.min(props.prefs.zoomSize,innerWidth-32,innerHeight-32);
  const x = r.right+size+20<innerWidth ? r.right+12 : Math.max(10,r.left-size-12);
  pos.value={width:size+"px",height:size+"px",left:x+"px",top:Math.max(10,Math.min(innerHeight-size-10,r.top+r.height/2-size/2))+"px"};
  open.value=true;
  window.addEventListener("keydown",key,true);
}
watch(src,()=>{failed.value=false;close()});
watch(()=>props.prefs.zoom,close);
onBeforeUnmount(close);
</script>
<template>
  <button type="button" class="studio-art" :title="name" :disabled="failed || !name || prefs.zoom==='off'"
    @mouseenter="show($event,'hover')" @mouseleave="prefs.zoom==='hover' && close()" @click.stop="show($event,'click')">
    <img v-if="name && !failed" :key="src" :src="src" alt="" @error="failed=true" />
    <strong v-else-if="mode">{{ String(index).padStart(2,'0') }}</strong>
    <svg v-else viewBox="0 0 24 24" width="22" height="22" stroke="currentColor" fill="none"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="m3 17 6-7 6 6 3-3 3 3"/><circle cx="16" cy="8" r="2"/></svg>
    <span v-if="prefs.numbers">{{ String(index).padStart(2,'0') }}</span>
  </button>
  <Teleport to="body">
    <div v-if="open" class="studio-zoom" :class="{hover:prefs.zoom==='hover'}" @pointerdown.stop @click.stop="close">
      <img :src="src" :alt="name" :style="pos" />
    </div>
  </Teleport>
</template>
<style scoped>
.studio-art{position:relative;display:grid;place-items:center;overflow:hidden;border:0;border-radius:6px;color:#99a49b;background:#141615;padding:0;cursor:zoom-in}
.studio-art:disabled{cursor:default}
.studio-art img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center 25%}
.studio-art span{position:absolute;top:3px;left:3px;padding:2px 4px;background:#101210ce;border-radius:4px;color:#fff;font:600 10px Consolas,monospace}
.studio-zoom{position:fixed;inset:0;background:#0009;z-index:20000;cursor:zoom-out}
.studio-zoom.hover{background:none;pointer-events:none}
.studio-zoom img{position:absolute;object-fit:contain;filter:drop-shadow(0 6px 22px #000b)}
.studio-zoom:not(.hover) img{inset:0!important;margin:auto}
</style>
