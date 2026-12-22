<script setup lang="ts">
import { computed } from "vue";
import { FilButton, FilChipGrid, FilSegmented, FilSelect } from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import profiles from "../../../../data/modelResolutionProfiles.json";

const { state } = defineProps<{
  state: { nodeState: Record<string, unknown>; ui: { vertical?: boolean; manual?: boolean } };
}>();
const { t } = useI18n();
// Ordered by long-to-short edge ratio in both orientations.
const horizontal = ["1:1", "5:4", "9:7", "4:3", "7:5", "3:2", "8:5", "5:3", "16:9", "2:1", "19:9", "21:9", "3:1", "32:9"];
const flip = (ratio: string) => ratio.split(":").reverse().join(":");
type ProfileId = keyof typeof profiles;
const profileIds = Object.keys(profiles) as ProfileId[];
const profileLabels = Object.fromEntries(profileIds.map(id => [id, profiles[id].label]));
const profileId = computed(() => state.nodeState.profile as ProfileId);
const profile = computed(() => profiles[profileId.value]);
const ratio = computed(() => String(state.nodeState.aspect_ratio));
const parts = computed(() => ratio.value.split(":"));
const megapixels = computed(() => Number(state.nodeState.megapixels));
const unit = computed(() => t("mr_mp", "MP"));
const quickLabel = (mp: number) => `${mp} ${unit.value}`;
const quickSizes = computed(() => profile.value.quick_mp.map(quickLabel));
const mpStep = computed(() => profile.value.min_mp === 0.0625 ? 0.0025 : 0.01);
const ticks = computed(() => {
  const { min_mp, quick_mp, max_mp } = profile.value;
  // Avoid overlapping the long fractional minimum with the first preset.
  return [...new Set([...(mpStep.value === 0.01 ? [min_mp] : []), ...quick_mp, max_mp])];
});
const vertical = computed(() => state.ui.vertical ?? (
  parts.value.length === 2 && Number(parts.value[0]) < Number(parts.value[1])
));
const ratios = computed(() => vertical.value ? horizontal.map(flip) : horizontal);
const manual = computed(() => state.ui.manual ?? !ratios.value.includes(ratio.value));

// Python's round() uses ties-to-even. Match ResolutionSelector on half-grid sizes.
function snap(value: number, grid: number) {
  const steps = value / grid;
  const lower = Math.floor(steps);
  return ((steps - lower === 0.5) ? lower + (lower % 2) : Math.round(steps)) * grid;
}

const size = computed(() => {
  const match = /^\s*([0-9]{1,9})\s*:\s*([0-9]{1,9})\s*$/.exec(ratio.value);
  const p = profile.value;
  const mp = megapixels.value;
  if (!match || !p || !Number.isFinite(mp) || mp < p.min_mp || mp > p.max_mp) return null;
  const w = Number(match[1]);
  const h = Number(match[2]);
  if (w < 1 || h < 1) return null;
  let scale = Math.sqrt(mp * 1024 * 1024 / (w * h));
  if ("max_ratio" in p) {
    if (Math.max(w, h) > p.max_ratio * Math.min(w, h)) {
      return { valid: false, error: `1:${p.max_ratio} – ${p.max_ratio}:1` } as const;
    }
    scale = Math.max(p.min_side / Math.min(w, h), Math.min(scale, p.max_side / Math.max(w, h)));
  }
  let width = snap(w * scale, p.multiple);
  let height = snap(h * scale, p.multiple);
  if ("max_ratio" in p) {
    const short = Math.min(width, height);
    const area = p.max_mp * 1024 * 1024;
    const long = Math.min(Math.max(width, height), short * p.max_ratio,
      Math.floor(area / (short * p.multiple)) * p.multiple);
    [width, height] = w >= h ? [long, short] : [short, long];
  }
  const valid = Math.min(width, height) >= p.min_side && Math.max(width, height) <= p.max_side;
  const longest = Math.max(width, height);
  return { width, height, valid, frame: { width: `${76 * width / longest}px`, height: `${76 * height / longest}px` } };
});

function selectProfile(id: ProfileId) {
  state.nodeState.profile = id;
  state.nodeState.megapixels = profiles[id].default_mp;
}

function selectOrientation(next: boolean) {
  if (next !== vertical.value && !manual.value && ratio.value !== "1:1") {
    state.nodeState.aspect_ratio = flip(ratio.value);
  }
  state.ui.vertical = next;
}

function selectRatio(value: string) {
  state.ui.vertical = vertical.value;
  state.ui.manual = false;
  state.nodeState.aspect_ratio = value;
}

function changePart(index: number, event: Event) {
  const values = [parts.value[0] ?? "", parts.value[1] ?? ""];
  values[index] = (event.target as HTMLInputElement).value;
  state.nodeState.aspect_ratio = values.join(":");
}

function changeMp(event: Event, commit = false) {
  const input = event.target as HTMLInputElement;
  const next = input.valueAsNumber;
  if (Number.isFinite(next) && next >= profile.value.min_mp && next <= profile.value.max_mp) {
    state.nodeState.megapixels = next;
  } else if (commit) {
    input.value = String(megapixels.value);
  }
}
</script>

<template>
  <div v-if="profile" class="model-resolution">
    <FilSelect :model-value="profileId" :options="profileIds" :option-labels="profileLabels"
      :label="t('mr_model', 'Model')" inline-label @update:model-value="selectProfile" />

    <div class="section">
      <FilSegmented class="orientation" role="group" :aria-label="t('mr_orientation', 'Orientation')"
        :model-value="vertical ? 'portrait' : 'landscape'" :options="['landscape', 'portrait']"
        :option-labels="{ landscape: t('mr_horizontal', 'Landscape'), portrait: t('mr_vertical', 'Portrait') }"
        @update:model-value="selectOrientation($event === 'portrait')" />
      <div class="ratio-presets">
        <FilChipGrid class="presets" :columns="4" :model-value="manual ? '' : ratio" :options="ratios"
          :aria-label="t('mr_ratios', 'Aspect ratios')" @update:model-value="selectRatio" />
        <FilButton class="custom-ratio" type="button" :label="t('mr_custom', 'Custom ratio')" :variant="manual ? 'accent' : 'standard'"
          :aria-expanded="manual" @click="state.ui.manual = true" />
      </div>
      <div v-if="manual" class="ratio-input">
        <input type="text" inputmode="numeric" maxlength="9" :value="parts[0]" :aria-label="t('mr_ratio_w', 'Ratio width')" @input="changePart(0, $event)" />
        <span aria-hidden="true">:</span>
        <input type="text" inputmode="numeric" maxlength="9" :value="parts[1]" :aria-label="t('mr_ratio_h', 'Ratio height')" @input="changePart(1, $event)" />
      </div>
    </div>

    <div class="section">
      <label class="line target">
        <span>{{ t("mr_target", "Target size") }}</span>
        <input type="number" :step="mpStep" :min="profile.min_mp" :max="profile.max_mp" :value="megapixels"
          @input="changeMp($event)" @change="changeMp($event, true)" @keydown.enter.prevent="changeMp($event, true)" />
        <span>{{ unit }}</span>
      </label>
      <input class="slider" type="range" :step="mpStep" :min="profile.min_mp" :max="profile.max_mp" :value="megapixels"
        :aria-label="t('mr_slider', 'Target size slider')" @input="changeMp($event)" />
      <div class="ticks" aria-hidden="true">
        <span v-for="tick in ticks" :key="tick"
          :style="{ left: `${100 * (tick - profile.min_mp) / (profile.max_mp - profile.min_mp)}%` }">{{ tick }}</span>
      </div>
      <FilChipGrid class="quick" :columns="quickSizes.length" :model-value="quickLabel(megapixels)" :options="quickSizes"
        :aria-label="t('mr_quick', 'Quick sizes')" @update:model-value="state.nodeState.megapixels = Number.parseFloat($event)" />
    </div>

    <div class="section">
      <div v-if="size?.valid" class="preview">
        <div class="preview-grid" aria-hidden="true">
          <div class="frame" :style="size.frame" />
          <span>{{ ratio }}</span>
        </div>
        <output>{{ size.width }} × {{ size.height }}</output>
      </div>
      <p v-else-if="size?.error" class="resolution-error" role="status">{{ t("mr_ratios", "Aspect ratios") }} · {{ size.error }}</p>
      <p v-else class="resolution-error" role="status">
        {{ size ? `${size.width} × ${size.height}. ${t("mr_side_limits", "Allowed side length")} ${profile.min_side}–${profile.max_side} px.` : t("mr_invalid", "Enter two positive integers for the aspect ratio.") }}
      </p>
    </div>
  </div>
</template>

<style scoped>
.model-resolution {
  box-sizing: border-box;
  min-width: 0;
  padding: 4px 6px;
  color: var(--fil-text);
  font: 11px/1.3 var(--fil-font-sans, system-ui, sans-serif);
}
input:not([type="range"]) {
  box-sizing: border-box;
  min-width: 0;
  height: var(--fil-control-h);
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-field-radius);
  background: var(--fil-panel-alt);
  color: var(--fil-text);
  font: 12px ui-monospace, "Cascadia Code", Consolas, monospace;
}
.model-resolution input:focus-visible { outline: 2px solid var(--fil-accent); outline-offset: -2px; }
.section { margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--fil-border); }
.orientation { margin-bottom: 6px; }
.orientation :deep(.fil-w-pill) { grid-column: 1 / -1; }
.ratio-presets { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 5px; }
.ratio-presets .presets { grid-column: 1 / -1; grid-row: 1 / span 4; grid-template-rows: subgrid; }
.ratio-presets .custom-ratio { grid-column: 3 / -1; grid-row: 4; height: auto; }
.ratio-input { display: grid; grid-template-columns: 1fr auto 1fr; gap: 5px; align-items: center; margin-top: 6px; }
.ratio-input input, .target input { text-align: center; }
.target { display: flex; align-items: center; gap: 6px; color: var(--fil-muted); }
.target span:first-child { flex: 1; }
.target input { width: 80px; }
.quick :deep(.fil-w-chip) { padding-inline: 1px; }
.slider { display: block; width: 100%; margin: 6px 0 0; accent-color: var(--fil-accent); cursor: pointer; }
.ticks { position: relative; height: 15px; margin: 2px 9px 4px; font-size: 10px; color: var(--fil-muted); }
.ticks span { position: absolute; transform: translateX(-50%); }
.preview {
  display: grid;
  grid-template-columns: minmax(84px, 1fr) minmax(0, 1.3fr);
  align-items: center;
  overflow: hidden;
  min-height: 86px;
  border: 1px solid var(--fil-border);
  border-radius: var(--fil-field-radius);
  background: var(--fil-panel-alt);
}
.preview-grid {
  --grid-line: color-mix(in srgb, var(--fil-muted) 20%, transparent);
  position: relative;
  display: grid;
  place-items: center;
  height: 84px;
  border-right: 1px solid var(--fil-border);
  background-image: linear-gradient(var(--grid-line) 1px, transparent 1px), linear-gradient(90deg, var(--grid-line) 1px, transparent 1px);
  background-size: 8px 8px;
}
.frame { box-sizing: border-box; border: 2px solid var(--fil-accent); border-radius: var(--fil-radius); }
.preview-grid span { position: absolute; max-width: 96%; overflow: hidden; text-overflow: ellipsis; font-weight: 650; font-size: 11px; }
output { text-align: center; font-size: 17px; font-weight: 650; font-variant-numeric: tabular-nums; white-space: nowrap; }
.resolution-error { margin: 0; padding: 8px; border: 1px solid var(--fil-danger); border-radius: var(--fil-field-radius); color: var(--fil-danger); }
</style>
