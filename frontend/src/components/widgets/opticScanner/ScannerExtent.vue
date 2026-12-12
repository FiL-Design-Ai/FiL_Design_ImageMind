<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "@/composables/useI18n";

const props=defineProps<{name:string; width:number; height:number; box:number[]; mirrored:number[]; override?:number[] | null}>();
const emit=defineEmits<{save:[box:number[] | null]; select:[]}>();
const {t}=useI18n();
const measured=computed(()=>props.box.map((v,i)=>Math.round((v+[
  1000-props.mirrored[2]!,props.mirrored[1]!,1000-props.mirrored[0]!,props.mirrored[3]!
][i]!)/2)));
const draft=ref<number[]>([]);
watch(()=>props.override??measured.value, value=>{draft.value=[...value];},{immediate:true});
const valid=computed(()=>draft.value.length===4 && draft.value.every(n=>Number.isInteger(n)&&n>=0&&n<=1000)
  && draft.value[0]!<draft.value[2]! && draft.value[1]!<draft.value[3]!);
const edges = computed(() => [["left", t("scn_extent_left", "Left")],["top", t("scn_extent_top", "Top")],["right", t("scn_extent_right", "Right")],["bottom", t("scn_extent_bottom", "Bottom")]] as const);
function change(i:number,event:Event){draft.value[i]=(event.target as HTMLInputElement).valueAsNumber;}
</script>
<template>
  <details class="extent" @focusin="emit('select')">
    <summary>{{ t("scn_extent","Object bounds") }} · {{ name }}</summary>
    <div class="extent-frame" :style="{aspectRatio:width+'/'+height}" aria-hidden="true">
      <div v-if="valid" :style="{left:draft[0]!/10+'%',top:draft[1]!/10+'%',width:(draft[2]!-draft[0]!)/10+'%',height:(draft[3]!-draft[1]!)/10+'%'}" />
    </div>
    <form @submit.prevent="valid && emit('save',[...draft])">
      <fieldset>
        <legend>{{ t("scn_extent_scale","Coordinates (0–1000)") }}</legend>
        <label v-for="([key,label],i) in edges" :key="key">{{ label }}
          <input type="number" min="0" max="1000" step="1" :value="draft[i]" @input="change(i,$event)" />
        </label>
      </fieldset>
      <button type="submit" :disabled="!valid">{{ t("scn_extent_save","Apply bounds") }}</button>
      <button v-if="override" type="button" @click="emit('save',null)">{{ t("scn_extent_restore","Restore measurement") }}</button>
    </form>
  </details>
</template>
<style scoped>
.extent-frame{max-width:150px;max-height:130px;border:1px solid currentColor;margin:.4em auto;position:relative}
.extent-frame div{border:2px solid var(--p-primary-color,#52adeb);position:absolute;box-sizing:border-box}
fieldset{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.4em;margin:4px 0}
input{width:100%;box-sizing:border-box}
</style>
