<script setup lang="ts">
import { onMounted, ref } from "vue";
import { usePanelText } from "@/composables/usePanelText";
import { THUMB_SIZES, ZOOM_SIZES, thumbnailSize, type CyclerPreferences } from "./preferences";

defineProps<{ id: string }>();
const draft = defineModel<CyclerPreferences>({ required: true });
const emit = defineEmits<{ apply: []; cancel: [] }>();
const tr = usePanelText();
const firstField = ref<HTMLSelectElement | null>(null);
onMounted(() => firstField.value?.focus({ preventScroll: true }));
</script>

<template>
  <form
    :id="id"
    class="fil-cycler-preferences"
    role="region"
    :aria-labelledby="id + '-title'"
    @pointerdown.stop
    @keydown.esc.stop.prevent="emit('cancel')"
    @keydown.stop
    @submit.prevent="emit('apply')"
  >
    <h3 :id="id + '-title'">{{ tr('Model Cycler settings', 'Настройки Model Cycler') }}</h3>
    <div class="fil-cycler-settings-groups">
      <fieldset>
        <legend>{{ tr('Queue', 'Очередь') }}</legend>
        <label>
          {{ tr('Layout', 'Вид списка') }}
          <select ref="firstField" v-model="draft.view" name="view">
            <option value="cards">{{ tr('Cards', 'Карточки') }}</option>
            <option value="compact">{{ tr('Compact', 'Компактно') }}</option>
          </select>
        </label>
        <label>
          {{ tr('File size', 'Размер файла') }}
          <input v-model="draft.showSize" type="checkbox" name="showSize" role="switch" />
        </label>
        <label>
          {{ tr('Model folder', 'Папка модели') }}
          <input v-model="draft.showFolder" type="checkbox" name="showFolder" role="switch" />
        </label>
      </fieldset>
      <fieldset>
        <legend>{{ tr('Artwork', 'Изображения') }}</legend>
        <label>
          {{ tr('Thumbnail', 'Миниатюра') }}
          <select v-model="draft.thumb" name="thumb">
            <option v-for="size in THUMB_SIZES" :key="size" :value="size">
              {{ thumbnailSize(draft.view, size) }} px
            </option>
          </select>
        </label>
        <label>
          {{ tr('Enlarge', 'Увеличение') }}
          <select v-model="draft.zoom" name="zoom">
            <option value="hover">{{ tr('On hover', 'Наведение') }}</option>
            <option value="click">{{ tr('On click', 'Клик') }}</option>
            <option value="off">{{ tr('Off', 'Выкл.') }}</option>
          </select>
        </label>
        <label>
          {{ tr('Preview size', 'Размер превью') }}
          <select v-model="draft.zoomSize" name="zoomSize" :disabled="draft.zoom === 'off'">
            <option v-for="size in ZOOM_SIZES" :key="size" :value="size">{{ size }} px</option>
          </select>
        </label>
      </fieldset>
    </div>
    <footer>
      <button type="button" class="fil-cycler-settings-cancel" @click="emit('cancel')">
        {{ tr('Cancel', 'Отмена') }}
      </button>
      <button type="submit" class="fil-cycler-settings-apply">{{ tr('Apply', 'Применить') }}</button>
    </footer>
  </form>
</template>

<style scoped>
.fil-cycler-preferences {
  --prefs-line: #343a32;
  display: grid;
  min-width: 0;
  gap: 9px;
  padding: 10px 11px 0;
  border: 1px solid #44493d;
  border-radius: 10px;
  background: #171a17;
  color-scheme: dark;
}

.fil-cycler-preferences h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.fil-cycler-settings-groups {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  gap: 8px;
}

.fil-cycler-settings-groups fieldset {
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 1px solid var(--prefs-line);
  border-radius: 8px;
  background: #1d211d;
}

.fil-cycler-settings-groups legend {
  margin-inline-start: 5px;
  padding: 0 4px;
  color: #b7c1b2;
  font-size: 11px;
  font-weight: 650;
}

.fil-cycler-settings-groups label {
  display: flex;
  justify-content: space-between;
  align-items: center;
  min-height: 33px;
  gap: 6px;
  padding: 3px 8px;
  font-size: 12px;
  line-height: 1.25;
}

.fil-cycler-settings-groups label + label {
  border-top: 1px solid #ffffff0b;
}

.fil-cycler-settings-groups select {
  min-width: 0;
  width: min(52%, 106px);
  min-height: 27px;
  padding: 2px 5px;
  border: 1px solid #414a3d;
  border-radius: 5px;
  background: #171b17;
  color: var(--fil-text);
  font-size: 11px;
}

.fil-cycler-settings-groups select:disabled {
  opacity: 0.55;
}

.fil-cycler-settings-groups input {
  display: inline-flex;
  align-items: center;
  margin: 0;
  appearance: none;
  box-sizing: border-box;
  flex: none;
  width: 31px;
  height: 17px;
  border-radius: 12px;
  border: 1px solid #5b6559;
  background: #3a4339;
  padding: 2px;
  cursor: pointer;
}
.fil-cycler-settings-groups input::before {
  content: "";
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: #d3dbcf;
}
.fil-cycler-settings-groups input:checked {
  background: var(--fil-accent);
  border-color: var(--fil-accent);
}
.fil-cycler-settings-groups input:checked::before {
  margin-inline-start: auto;
  background: var(--fil-accent-ink);
}

.fil-cycler-preferences footer {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
  margin-inline: -11px;
  padding: 8px 11px;
  border-top: 1px solid var(--prefs-line);
  border-radius: 0 0 9px 9px;
  background: #141714;
}

.fil-cycler-preferences button {
  min-height: 29px;
  padding: 3px 9px;
  border: 1px solid var(--prefs-line);
  border-radius: 6px;
  background: transparent;
  color: var(--fil-text);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.fil-cycler-preferences button:hover { filter: brightness(1.15); }

.fil-cycler-preferences .fil-cycler-settings-apply {
  border-color: var(--fil-accent);
  background: var(--fil-accent);
  color: var(--fil-accent-ink);
  font-weight: 650;
}

.fil-cycler-preferences :is(button, input, select):focus-visible {
  outline: 2px solid var(--fil-accent);
  outline-offset: 1px;
}
</style>
