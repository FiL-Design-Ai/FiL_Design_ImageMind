<script setup lang="ts">
/**
 * 👑 FiL Ultimate Upscale — Native ComfyUI Widget Layout.
 * Every setting is presented in the classic, predictable ComfyUI node format:
 * inline labels on the left, responsive controls on the right, zero clutter,
 * zero text truncation, and full immediate visibility.
 */
import { computed } from "vue";
import {
  FilSlider,
  FilNumberInput,
  FilSelect,
} from "@/components/widgets";
import { useI18n } from "@/composables/useI18n";
import { findFilWidget } from "@/nodes2/util";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import { ULTIMATE_UPSCALE_SOCKET_INPUTS } from "@/nodes2/nodes/ultimate_upscale";
import type { FilNodeState } from "@/nodes2/filState";

const props = defineProps<{ state: FilNodeState }>();
const { t } = useI18n();

const { setFieldEl, isLinked } = useWidgetSockets(props.state, ULTIMATE_UPSCALE_SOCKET_INPUTS);
const linkedTip = (name: string, own: string) =>
  isLinked(name) ? t("fld_linked_tt", "Driven by the connected input — disconnect it to edit here.") : own;

function numberField(name: string, fallback: number) {
  return computed({
    get: () => {
      const raw = Number(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback);
      return Number.isFinite(raw) ? raw : fallback;
    },
    set: (v: number) => {
      props.state.nodeState[name] = v;
      const w = props.state.node ? findFilWidget(props.state.node, name) : null;
      if (w) w.value = v;
    },
  });
}

function stringField(name: string, fallback: string) {
  return computed({
    get: () => String(props.state.nodeState[name] ?? props.state.initialValues[name] ?? fallback),
    set: (v: string) => {
      props.state.nodeState[name] = v;
      const w = props.state.node ? findFilWidget(props.state.node, name) : null;
      if (w) w.value = v;
    },
  });
}

function comboOptions(name: string, fallback: string[]): string[] {
  const node = props.state.node;
  const w = node ? findFilWidget(node, name) : null;
  const vals = (w as { options?: { values?: unknown } } | null)?.options?.values;
  return Array.isArray(vals) && vals.length ? (vals as string[]) : fallback;
}

// Model widgets
const scaleBy = numberField("scale_by", 2.0);
const tileSize = numberField("tile_size", 1024);
const overlap = numberField("overlap", 64);
const denoise = numberField("denoise", 0.35);
const refineStrength = numberField("refine_strength", 1.0);
const steps = numberField("steps", 20);
const cfg = numberField("cfg", 6.0);
const samplerName = stringField("sampler_name", "euler");
const scheduler = stringField("scheduler", "normal");
const seedValue = numberField("seed", 0);
const controlAfterGenerate = stringField("control_after_generate", "randomize");
const traversalMode = stringField("traversal_mode", "Linear");
const seamFixMode = stringField("seam_fix_mode", "None");
const seamFixDenoise = numberField("seam_fix_denoise", 0.20);
const seamFixWidth = numberField("seam_fix_width", 64);
const batchSize = numberField("batch_size", 1);

// Options
const samplerOptions = computed(() => comboOptions("sampler_name", ["euler"]));
const schedulerOptions = computed(() => comboOptions("scheduler", ["normal"]));
const traversalOptions = computed(() => comboOptions("traversal_mode", ["Linear", "Chess"]));
const seamFixOptions = computed(() => comboOptions("seam_fix_mode", ["None", "Band Pass", "Half Tile"]));
const controlOptions = computed(() => comboOptions("control_after_generate", ["randomize", "fixed", "increment", "decrement"]));

const scalePresets = [1.5, 2.0, 3.0, 4.0];
</script>

<template>
  <div class="fil-uup-root">
    <!-- Scale Multiplier with Quick Chips -->
    <div class="fil-uup-scale-row" :ref="(el) => setFieldEl('scale_by', el)">
      <div class="fil-uup-chips">
        <button
          v-for="s in scalePresets"
          :key="s"
          type="button"
          class="fil-uup-chip"
          :class="{ active: Math.abs(scaleBy - s) < 0.01 }"
          :disabled="isLinked('scale_by')"
          @click="scaleBy = s"
        >
          {{ s.toFixed(1) }}x
        </button>
      </div>
      <FilSlider
        :model-value="scaleBy"
        :min="1.0"
        :max="8.0"
        :step="0.05"
        :disabled="isLinked('scale_by')"
        :label="t('uup_p_scale_by', 'scale_by')"
        inline-label
        :title="linkedTip('scale_by', t('uup_scale_by', 'Upscale factor multiplier.'))"
        @update:model-value="(v: number) => (scaleBy = v)"
      />
    </div>

    <!-- Tile Size & Overlap -->
    <FilNumberInput
      :model-value="tileSize"
      :min="256"
      :max="4096"
      :step="64"
      :label="t('uup_p_tile_size', 'tile_size')"
      inline-label
      :title="t('uup_tile_size', 'Tile dimension in pixels (width and height). Recommended: 1024 for SDXL/Flux, 512 for SD1.5.')"
      @update:model-value="(v: number) => (tileSize = v)"
    />

    <FilNumberInput
      :model-value="overlap"
      :min="16"
      :max="512"
      :step="8"
      :label="t('uup_p_overlap', 'overlap')"
      inline-label
      :title="t('uup_overlap', 'Tile overlap in pixels. 64-128px provides smooth seamless blending.')"
      @update:model-value="(v: number) => (overlap = v)"
    />

    <!-- Denoise Strength -->
    <div :ref="(el) => setFieldEl('denoise', el)">
      <FilSlider
        :model-value="denoise"
        :min="0.0"
        :max="1.0"
        :step="0.01"
        :disabled="isLinked('denoise')"
        :label="t('uup_p_denoise', 'denoise')"
        inline-label
        :title="linkedTip('denoise', t('uup_denoise', 'Sampling denoise. Higher values can redraw skin, lettering and geometry.'))"
        @update:model-value="(v: number) => (denoise = v)"
      />
    </div>

    <div :ref="(el) => setFieldEl('refine_strength', el)">
      <FilSlider
        :model-value="refineStrength"
        :min="0"
        :max="1"
        :step="0.01"
        :disabled="isLinked('refine_strength')"
        :label="t('uup_p_refine_strength', 'Refinement mix')"
        inline-label
        :title="linkedTip('refine_strength', t('uup_refine_strength', 'Mix refined detail into the pixel-upscale base. Zero skips diffusion; denoise controls sampling separately.'))"
        @update:model-value="(v: number) => (refineStrength = v)"
      />
    </div>
    <p class="fil-uup-mask-hint">{{ t('uup_mask_hint', 'refine_mask: white allows changes, black protects the pixel-upscale base. Without a mask, the whole image is refined.') }}</p>

    <!-- Steps & CFG -->
    <div :ref="(el) => setFieldEl('steps', el)">
      <FilNumberInput
        :model-value="steps"
        :min="1"
        :max="100"
        :step="1"
        :disabled="isLinked('steps')"
        :label="t('uup_p_steps', 'steps')"
        inline-label
        :title="linkedTip('steps', t('uup_steps', 'Sampling steps for each tile.'))"
        @update:model-value="(v: number) => (steps = v)"
      />
    </div>

    <div :ref="(el) => setFieldEl('cfg', el)">
      <FilNumberInput
        :model-value="cfg"
        :min="0.0"
        :max="30.0"
        :step="0.1"
        :disabled="isLinked('cfg')"
        :label="t('uup_p_cfg', 'cfg')"
        inline-label
        :title="linkedTip('cfg', t('uup_cfg', 'Classifier-Free Guidance scale.'))"
        @update:model-value="(v: number) => (cfg = v)"
      />
    </div>

    <!-- Sampler & Scheduler -->
    <FilSelect
      :model-value="samplerName"
      :options="samplerOptions"
      :label="t('uup_p_sampler', 'sampler_name')"
      inline-label
      :title="t('uup_sampler_name', 'Sampling algorithm.')"
      @update:model-value="(v: string) => (samplerName = v)"
    />

    <FilSelect
      :model-value="scheduler"
      :options="schedulerOptions"
      :label="t('uup_p_scheduler', 'scheduler')"
      inline-label
      :title="t('uup_scheduler', 'Noise scheduler.')"
      @update:model-value="(v: string) => (scheduler = v)"
    />

    <!-- Seed & Control After Generate -->
    <div :ref="(el) => setFieldEl('seed', el)">
      <FilNumberInput
        :model-value="seedValue" seed-action :seed-mode-linked="isLinked('control_after_generate')" @new-fixed="controlAfterGenerate = 'fixed'"
        :min="0"
        :max="0xFFFFFFFFFFFFFFFF"
        :step="1"
        :disabled="isLinked('seed')"
        :label="t('uup_p_seed', 'seed')"
        inline-label
        :title="linkedTip('seed', t('uup_seed', 'Random seed for tile generation.'))"
        @update:model-value="(v: number) => (seedValue = v)"
      />
    </div>

    <FilSelect
      :model-value="controlAfterGenerate"
      :options="controlOptions"
      :disabled="isLinked('seed')"
      :label="t('uup_p_after_generate', 'control_after_generate')"
      inline-label
      :title="t('uup_after_generate', 'What ComfyUI does to the seed after generation (randomize / fixed / increment / decrement).')"
      @update:model-value="(v: string) => (controlAfterGenerate = v)"
    />

    <!-- Traversal Order & Seam Fix Mode -->
    <FilSelect
      :model-value="traversalMode"
      :options="traversalOptions"
      :label="t('uup_p_traversal', 'traversal_mode')"
      inline-label
      :title="t('uup_traversal_mode', 'Order of independent tiles. Later tiles do not receive earlier results as context.')"
      @update:model-value="(v: string) => (traversalMode = v)"
    />

    <FilSelect
      :model-value="seamFixMode"
      :options="seamFixOptions"
      :label="t('uup_p_seam_fix', 'seam_fix_mode')"
      inline-label
      :title="t('uup_seam_fix_mode', 'Optional sampling pass across tile boundaries; results depend on the model and settings.')"
      @update:model-value="(v: string) => (seamFixMode = v)"
    />

    <!-- Seam Fix Parameters (shown only when Seam Fix is active) -->
    <template v-if="seamFixMode !== 'None'">
      <FilSlider
        :model-value="seamFixDenoise"
        :min="0.0"
        :max="1.0"
        :step="0.01"
        :label="t('uup_p_seam_denoise', 'seam_fix_denoise')"
        inline-label
        :title="t('uup_seam_fix_denoise', 'Denoise strength for the seam repair pass.')"
        @update:model-value="(v: number) => (seamFixDenoise = v)"
      />

      <FilNumberInput
        :model-value="seamFixWidth"
        :min="16"
        :max="256"
        :step="8"
        :label="t('uup_p_seam_width', 'seam_fix_width')"
        inline-label
        :title="t('uup_seam_fix_width', 'Width in pixels of the seam repair strip.')"
        @update:model-value="(v: number) => (seamFixWidth = v)"
      />
    </template>

    <!-- Batch Size -->
    <FilNumberInput
      :model-value="batchSize"
      :min="1"
      :max="8"
      :step="1"
      :label="t('uup_p_batch', 'batch_size')"
      inline-label
      :title="t('uup_batch_size', 'Number of tiles to process simultaneously in VRAM.')"
      @update:model-value="(v: number) => (batchSize = v)"
    />

    <!-- Subtle Metrics HUD Footer -->
    <div class="fil-uup-hud">
      <span>{{ scaleBy.toFixed(2) }}x</span>
      <span class="fil-uup-hud-dot">•</span>
      <span>{{ tileSize }}×{{ tileSize }} px</span>
      <span class="fil-uup-hud-dot">•</span>
      <span>{{ overlap }}px overlap ({{ Math.round((overlap / tileSize) * 100) }}%)</span>
    </div>
  </div>
</template>

<style scoped>
.fil-uup-root {
  width: 100%;
  box-sizing: border-box;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--fil-node-gap, 6px);
  padding: var(--fil-node-pad, 6px);
  color: var(--fil-text, #e2e8f0);
  font-family: ui-sans-serif, system-ui, sans-serif;
}

.fil-uup-scale-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.fil-uup-mask-hint {
  margin: 0;
  color: var(--fil-muted, #94a3b8);
  font-size: 10px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.fil-uup-chips {
  display: flex;
  justify-content: flex-end;
  gap: 4px;
  margin-bottom: 2px;
}

.fil-uup-chip {
  padding: 1px 7px;
  background: var(--fil-surface-subtle, rgba(255, 255, 255, 0.05));
  border: 1px solid var(--fil-border, rgba(255, 255, 255, 0.1));
  border-radius: 4px;
  color: var(--fil-muted, #94a3b8);
  font-size: 10px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.12s ease;
}

.fil-uup-chip:hover:not(:disabled) {
  background: rgba(245, 158, 11, 0.15);
  color: #fbbf24;
  border-color: rgba(245, 158, 11, 0.4);
}

.fil-uup-chip.active {
  background: rgba(245, 158, 11, 0.25);
  color: #fbbf24;
  border-color: rgba(245, 158, 11, 0.6);
}

.fil-uup-chip:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.fil-uup-hud {
  display: flex;
  justify-content: center;
  align-items: center;
  gap: 6px;
  font-size: 10px;
  color: var(--fil-muted, #94a3b8);
  padding: 4px;
  margin-top: 2px;
  background: var(--fil-surface-subtle, rgba(255, 255, 255, 0.03));
  border: 1px solid var(--fil-border-subtle, rgba(255, 255, 255, 0.06));
  border-radius: 4px;
}

.fil-uup-hud-dot {
  color: var(--fil-border, rgba(255, 255, 255, 0.2));
}
</style>
