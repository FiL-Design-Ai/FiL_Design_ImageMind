# 👑 FiL Ultimate Upscale & 🧮 Upscaler Advanced — Архитектурная спецификация от 0 до 100

> **Статус документа:** Описание текущей реализации; техническая проверка и визуальная оценка качества учитываются отдельно.
> **Версия архитектуры:** ComfyUI V3 API / Vue 3 Native Node UI.  
> **Принцип:** Контроль разрешённых изменений, совместимость workflow и проверяемая сохранность защищённых пикселей. Диффузия и seam-fix не гарантируют сохранение деталей или отсутствие артефактов.

## Маска обработки и подмешивание деталей

К существующим входам добавлены `refine_mask` (необязательный MASK) и `refine_strength` (0–1, default 1). Старые входы и выходы не переставлены; прежние defaults сохранены. Без маски при силе 1 используется прежний путь обработки всего изображения.

- Маска имеет формат `[B,H,W]` и пространственный размер исходника. Белый разрешает обработку, чёрный сохраняет pixel-upscale базу, серый частично смешивает результат. Одна маска применяется ко всему пакету либо задаётся отдельная для каждого изображения. Ошибочные размеры, NaN и значения вне 0–1 отклоняются.
- Маска приводится к выровненному конечному холсту. Мягкие значения интерполируются, но обработка не распространяется на чёрные пиксели, проецируемые nearest-exact. Автоматического расширения/размытия маски нет.
- Маска каждого активного тайла передаётся в stock ComfyUI sampler как `noise_mask` фактического размера latent. Для 5D latent batch и временная ось задаются явно. Чёрные тайлы и seam-окна не вызывают VAE/sampling.
- После сборки и seam-fix применяется `base + refine_strength × mask × (refined - base)` с точным копированием базы при нулевом весе. Поэтому VAE, выравнивание цвета и seam-fix не могут изменить защищённые выходные пиксели.
- Сила 0 или полностью чёрная маска отключают диффузию и seam-fix; VAE и conditioning для этого режима не нужны. Pixel-upscale продолжает выполняться. Сила подмешивания не заменяет `denoise`: первый параметр регулирует результат, второй — sampling.
- `image` содержит окончательный результат; `tiles` — защищённые тайлы основного прохода с учётом силы подмешивания, до seam-fix.

Маска не выделяет кожу/текст автоматически и не восстанавливает нечитаемые символы. Реалистичность кожи не гарантируется этой функцией.

Проверено CPU-тестами: форматы/ошибки маски, пакеты, сетки 1×1/1×N/N×1/2×2, все режимы seam-fix, точное сохранение защищённых пикселей, пропуск неактивной диффузии, 4D/5D masks и контракты. Тесты панели, TypeScript и сборка проходят. 2026-11-07 live smoke на работающем ComfyUI прошёл: панель, связь refine_mask, сохранение/восстановление refine_strength и execution prompt. Тест перехватывает отправку prompt без исполнения. Отдельная проверка Nodes 2.0 и инференс нового масочного пути ещё не выполнены. Предыдущие рендеры ниже относятся к старому, немасочному пути.

---

## 1. Концепция и разделение ответственности (Architecture Separation)

В экосистеме апскейла FiL Design ImageMind реализовано строгое разделение задач между двумя взаимодополняющими узлами:

| Параметр | 👑 Ultimate Upscale (`FiLUltimateUpscale`) | 🧮 Upscaler Advanced (`FiLUpscaleTileCalc`) |
| :--- | :--- | :--- |
| **Роль** | **Автономный генеративный апскейлер «Всё-в-одном»** | **Математический калькулятор сетки и планировщик VRAM** |
| **Категория** | `FiL Design ImageMind/Image` | `FiL Design ImageMind/Image` |
| **Основной сценарий** | Подал картинку (+ модель апскейла + диффузию) $\rightarrow$ получил финальный ультра-четкий результат без швов. | Подал картинку $\rightarrow$ получил 20 выходов математики и сетки для сборки кастомных сложных графов. |
| **Внутренний пайплайн** | Pixel Super-Res $\rightarrow$ Tile Slicing $\rightarrow$ VAE Encode/Decode $\rightarrow$ Sampler $\rightarrow$ Seamless Blending $\rightarrow$ Seam Fix Pass. | Geometric Layout Calc $\rightarrow$ Overlap redistribution $\rightarrow$ Padding / Mask Blur $\rightarrow$ Latent resize & crop $\rightarrow$ Layout Dict. |
| **Выходы** | `IMAGE` (финальное изображение), `IMAGE` (пакет тайлов `tiles`). | 20 выходов (`image`, `tiles`, `upscale_by`, `denoise`, `tile_width`, `tile_height`, `mask_blur`, `tile_padding`, `overlap`, `width`, `height`, `tile_cols`, `tile_rows`, `tile_count`, `latent_w`, `latent_h`, `info`, `warnings`, `latent`, `latent_tiles`, `layout`). |
| **Интерфейс** | Нативный вертикальный ComfyUI layout: видимые строки, инлайн-лейблы, степперы `< >`, быстрое переключение множителя. | Чистый калькулятор с пресетами VRAM, переключателями геометрии, HUD-сводкой и визуализатором тайлов. |

---

## 2. 👑 Ultimate Upscale (`FiLUltimateUpscale`)

### 2.1. Backend Спецификация (`nodes/node_ultimate_upscale.py`)

Узел наследуется от `io.ComfyNode` (современный V3 API ComfyUI).

#### Входные сокеты и виджеты (`define_schema`):
1. **Входные сокеты (Inputs):**
   - `image` (`io.Image.Input`, Required): Исходное изображение тензор формата `[B, H, W, C]`, `float32`, диапазон $[0.0, 1.0]$.
   - `upscale_model` (`io.UpscaleModel.Input`, Optional): Веса модели апскейла (DAT-2, 4x-UltraSharp, ESRGAN, OmniSR). Если не подключено — выполняется высококачественный бикубический/Lanczos ресайз.
   - `model` (`io.Model.Input`, Optional): Диффузионная модель ComfyUI для обработки тайлов. Семейства вроде Qwen Image 2.1, FLUX 3 Klein и Z-Image требуют своих совместимых VAE, conditioning и настроек семплера; сам generic-интерфейс узла не гарантирует поддержку каждой модели.
   - `positive` (`io.Conditioning.Input`, Optional): Позитивное условие, обязательно при включённой диффузионной обработке.
   - `negative` (`io.Conditioning.Input`, Optional): Негативное условие для CFG, отличного от 1.0. При CFG 1.0 и пустом входе используется positive conditioning.
   - `vae` (`io.Vae.Input`, Optional): VAE для кодирования и декодирования тайлов; обязателен, когда диффузионная обработка включена.

> Для FLUX 3 Klein требуется prompt upsampler из модельного workflow до энкодера текста. Ultimate Upscale получает уже подготовленный `CONDITIONING` и сам prompt upsampling не выполняет. CFG и расписание шагов сверяй с конкретным checkpoint: distilled и base варианты могут требовать разные значения.
>
> **Приоритетные модели и результат проверки:** На локальной ComfyUI 0.43.0 Krea 2 Turbo прошла полный 2× upscale (`Krea2ModelSampling`, 8 шагов, CFG 1.0, 6 тайлов, Half Tile). MOSS-Image SFT прошла 1.5× upscale с 4 тайлами (`SkipLayerGuidanceDiT` на слое 22, Euler / `sgm_uniform`, 50 шагов, CFG 3 и нативный model shift); отдельно проверен Half Tile для одностолбцовой сетки 1×2. Это подтверждает указанные checkpoints, VAE и конфигурации на одной RTX 4080, но не гарантирует совместимость других вариантов модели и настроек.

2. **Параметры и виджеты (Widgets):**
   - `scale_by` (`io.Float.Input`, default `2.0`, min `1.0`, max `8.0`, step `0.05`): Множитель разрешения.
   - `tile_size` (`io.Int.Input`, default `1024`, min `256`, max `4096`, step `64`): Размер квадратного окна тайла в пикселях. Подбирается под модель и доступную VRAM.
   - `overlap` (`io.Int.Input`, default `64`, min `16`, max `512`, step `8`): Перекрытие между соседними тайлами.
   - `denoise` (`io.Float.Input`, default `0.35`, min `0.0`, max `1.0`, step `0.01`): Сила перерисовки диффузией (Denoising strength).
   - `steps` (`io.Int.Input`, default `20`, min `1`, max `100`): Шаги сэмплера на каждом тайле.
   - `cfg` (`io.Float.Input`, default `6.0`, min `0.0`, max `30.0`, step `0.1`): CFG scale; значение должно соответствовать конкретной модели.
   - `sampler_name` (`io.Combo.Input`, options=comfy.samplers.SAMPLER_NAMES, default `"euler"`): Алгоритм сэмплера.
   - `scheduler` (`io.Combo.Input`, options=comfy.samplers.SCHEDULER_NAMES, default `"normal"`): Планировщик шума.
   - `seed` (`io.Int.Input`, default `0`, control_after_generate=True): Сид генерации шума.
   - `traversal_mode` (`io.Combo.Input`, options=`["Linear", "Chess"]`, default `"Linear"`): Порядок обхода тайлов.
   - `seam_fix_mode` (`io.Combo.Input`, options=`["None", "Band Pass", "Half Tile"]`, default `"None"`): Алгоритм сглаживания швов.
   - `seam_fix_denoise` (`io.Float.Input`, default `0.20`, min `0.0`, max `1.0`, step `0.01`): Сила перерисовки швов.
   - `seam_fix_width` (`io.Int.Input`, default `64`, min `16`, max `256`, step `8`): Ширина полосы шва для сглаживания.
   - `batch_size` (`io.Int.Input`, default `1`, min `1`, max `8`): Количество тайлов, одновременно обрабатываемых в VRAM.

3. **Выходные сокеты (Outputs):**
   - `image` (`io.Image.Output`): Финальное монолитное изображение высокого разрешения.
   - `tiles` (`io.Image.Output`): Пакет (`batch`) обработанных тайлов для визуального инспектирования качества.

---

### 2.2. Математический движок диффузии тайлов (`common/upscale_diffusion.py`)

Главная проблема обычных тайловых апскейлеров — размытие при блендинге в латентном пространстве (Latent Blending Blur) и полосы на границах тайлов.  
В `FiLUltimateUpscale` применен **Pixel-Space Diffusion Pipeline**:

```mermaid
flowchart TD
    A["Входное изображение [B, H, W, C]"] --> B["Super-Resolution Pass (DAT-2 / Lanczos)"]
    B --> C["Выравнивание канваса (кратно 64px)"]
    C --> D["Расчет сетки тайлов (TileLayout: cols, rows, steps)"]
    D --> E["Порядок обхода (Linear или Chess/Шахматный)"]
    E --> F["Нарезка тайлов в Pixel Space [N, TH, TW, 3]"]
    F --> G["Пакетный VAE Encode -> Латенты"]
    G --> H["KSampler (model, denoise, steps, cfg)"]
    H --> I["Пакетный VAE Decode -> Пиксельные тайлы"]
    I --> J["Seamless Stitching (Cosine Feathering + Match Overlap Means)"]
    J --> K{"Seam Fix Mode?"}
    K -- "None" --> Z["Финальный результат"]
    K -- "Band Pass" --> L["Нарезка вертикальных и горизонтальных швов -> KSampler -> Альфа-блендинг"] --> Z
    K -- "Half Tile" --> M["Сдвиг сетки на 50% фазы -> 2D Hann Window -> Сглаживание"] --> Z
```

#### Ключевые алгоритмы:
1. **Шахматный порядок обхода (`Chess Traversal`):**
   $$\text{Белые тайлы: } (r + c) \pmod 2 = 0 \quad \longrightarrow \quad \text{Черные тайлы: } (r + c) \pmod 2 = 1$$
   Устраняет накопление градиентной ошибки, возникающей при последовательном обходе слева направо и сверху вниз.

2. **Матрица косинусного сглаживания (`Cosine Feathering Weight Matrix`):**
   Для тайла размера $H \times W$ с перекрытием $O$ по краям строится непрерывная весовая функция:
   $$w(x) = \begin{cases} 
   0.5 \left(1 - \cos\left(\pi \frac{x}{O}\right)\right), & x < O \\
   1.0, & O \le x \le W - O \\
   0.5 \left(1 - \cos\left(\pi \frac{W - x}{O}\right)\right), & x > W - O
   \end{cases}$$
   Двумерный вес: $W(x, y) = w_x(x) \cdot w_y(y)$. Это обеспечивает плавную сумму весов $\sum W = 1$ без видимых стыков.

3. **Коррекция яркости и цвета в зоне перекрытия (`Match Overlap Means`):**
   При независимой генерации тайлов диффузия может слегка сместить среднюю яркость или баланс белого. Перед впеканием тайла $T$ в канвас вычисляется дельта средних в зоне наложения:
   $$\Delta C = \text{mean}(Canvas_{overlap}) - \text{mean}(Tile_{overlap})$$
   $$Tile_{corrected} = \text{clamp}(Tile + \Delta C \cdot 0.85, 0.0, 1.0)$$

4. **Шовные проходы (`Seam Fix Passes`):**
   - **`Band Pass`:** Вырезаются узкие полосы шириной `seam_fix_width` строго по линиям границ соседних тайлов, прогоняются через легкий сэмплинг (`denoise = seam_fix_denoise`) и накладываются обратно с треугольной альфа-маской.
   - **`Half Tile`:** Создаются вторичные окна, центрированные на пересечениях тайлов, и смешиваются с 2D оконной маской. Для сетки в один ряд или один столбец обрабатываются полосы вдоль единственной оси стыков. Пакет `tiles` содержит результаты основного прохода; seam-fix применяется только к выходу `image`.

---

### 2.3. Frontend Архитектура (`UltimateUpscalePanel.vue`)

#### Концепция интерфейса — Нативный ComfyUI:
- **Структура:** Чистый вертикальный стек. Никаких вкладок (tabs), скрывающих настройки. Все параметры доступны мгновенно.
- **Инлайн-лейблы (`inline-label`):** Метка параметра всегда слева, элемент управления справа. Исключено усечение текста даже на узких нодах.
- **Степперы ComfyUI:** Числовые поля снабжены компактными кнопками приращения `<` и `>` в стандартном темном стиле ComfyUI.
- **Чипы быстрого выбора масштаба:** Кнопки `1.5x`, `2.0x`, `3.0x`, `4.0x` в верхней строке масштабирования.
- **Связность сокетов (`_filSocketPolicy: "linked"`):** Точки подключения на левой рамке ноды появляются **только** тогда, когда пользователь вытягивает связь или наводит курсор. Отсутствуют «осиротевшие» безымянные точки.

#### Дерево элементов `UltimateUpscalePanel.vue`:
```html
<div class="fil-uup-root">
  <!-- Строка 1: Множитель разрешения с чипами -->
  <div class="fil-uup-scale-row">
    <div class="fil-uup-chips"> [1.5x] [2.0x] [3.0x] [4.0x] </div>
    <FilSlider v-model="scaleBy" :min="1.0" :max="8.0" :step="0.05" label="Scale" />
  </div>

  <!-- Базовые параметры тайла -->
  <div class="fil-uup-row"><FilNumberInput v-model="tileSize" label="Tile size" /></div>
  <div class="fil-uup-row"><FilNumberInput v-model="overlap" label="Overlap" /></div>
  <div class="fil-uup-row"><FilSlider v-model="denoise" label="Denoise" /></div>

  <!-- Параметры сэмплера -->
  <div class="fil-uup-row"><FilNumberInput v-model="steps" label="Steps" /></div>
  <div class="fil-uup-row"><FilNumberInput v-model="cfg" label="CFG" /></div>
  <div class="fil-uup-row"><FilSelect v-model="samplerName" label="Sampler" /></div>
  <div class="fil-uup-row"><FilSelect v-model="scheduler" label="Scheduler" /></div>
  <div class="fil-uup-row"><FilNumberInput v-model="seedValue" label="Seed" /></div>
  <div class="fil-uup-row"><FilSelect v-model="controlAfterGenerate" label="Control after" /></div>

  <!-- Геометрия и устранение швов -->
  <div class="fil-uup-row"><FilSelect v-model="traversalMode" label="Traversal" /></div>
  <div class="fil-uup-row"><FilSelect v-model="seamFixMode" label="Seam fix" /></div>
  <!-- Условные поля для Seam Fix -->
  <div v-if="seamFixMode !== 'None'" class="fil-uup-subgroup">
    <div class="fil-uup-row"><FilSlider v-model="seamFixDenoise" label="Seam denoise" /></div>
    <div class="fil-uup-row"><FilNumberInput v-model="seamFixWidth" label="Seam width" /></div>
  </div>

  <div class="fil-uup-row"><FilNumberInput v-model="batchSize" label="Batch size" /></div>

  <!-- Статусный HUD футер -->
  <div class="fil-uup-footer">
    <span class="fil-uup-status-dot"></span>
    <span>Ready • Tile {{ tileSize }}px • Overlap {{ overlap }}px</span>
  </div>
</div>
```

---

## 3. 🧮 Upscaler Advanced (`FiLUpscaleTileCalc`)

### 3.1. Backend Спецификация (`nodes/node_upscale.py`)

Узел `FiLUpscaleTileCalc` спроектирован как **чистый математический калькулятор и планировщик сетки**. Он не выполняет внутреннюю диффузию, исключая дублирование кода и путаницу с `👑 Ultimate Upscale`.

#### Входные сокеты и виджеты:
1. `image` (`io.Image.Input`, Optional): Входное изображение для анализа геометрии.
2. `upscale_model` (`io.UpscaleModel.Input`, Optional): Модель супер-разрешения (если подключена, изображение на выходе `image` апскейлится через неё).
3. `latent` (`io.Latent.Input`, Optional): Входной латент. При подключении масштабируется методом `bislerp` и нарезается на `latent_tiles`.
4. `upscale_factor` (`io.Float.Input`, default `2.0`, min `0.1`, max `8.0`, step `0.25`): Коэффициент масштабирования.
5. `tile_size` (`io.Int.Input`, default `1024`, min `64`, max `2048`, step `64`): Базовый размер тайла.
6. `tile_overlap` (`io.Int.Input`, default `64`, min `0`, max `512`, step `8`): Перекрытие тайлов.
7. `auto_overlap` (`io.Boolean.Input`, default `False`): Авто-расчет перекрытия (~12.5% от размера тайла, минимум 32px).
8. `auto_mode` (`io.Boolean.Input`, default `False`): Режим «Full Auto» по профилям VRAM.
9. `auto_profile` (`io.Combo.Input`, options=`["Balanced", "Low VRAM", "Speed", "Quality", "Ultra Detail"]`): Профиль видеопамяти.
10. `manual_tile_cols` / `manual_tile_rows` (`io.Int.Input`, default `0`): Принудительное задание числа колонок и строк.
11. `non_square_tiles` (`io.Boolean.Input`, default `False`): Разрешение прямоугольных тайлов под соотношение сторон.
12. `auto_fix_thin_edges` (`io.Boolean.Input`, default `False`): Защита от тонких краевых полос путем адаптивного подбора размера тайла.

#### 20 Выходов математической сетки:
| Выход | Тип | Назначение |
| :--- | :--- | :--- |
| `image` | `IMAGE` | Апскейленное (если подключена модель) или исходное изображение |
| `tiles` | `IMAGE` | Пакет физически нарезанных тайлов изображения со сдвигом границ |
| `upscale_by` | `FLOAT` | Реальный примененный коэффициент масштабирования |
| `denoise` | `FLOAT` | Рекомендованная сила денойза на основе кратности апскейла |
| `tile_width` | `INT` | Итоговая ширина тайла (кратно 8 / 64) |
| `tile_height` | `INT` | Итоговая высота тайла (кратно 8 / 64) |
| `mask_blur` | `INT` | Радиус размытия маски для сборщика |
| `tile_padding` | `INT` | Геометрический паддинг тайла |
| `overlap` | `FLOAT` | Эффективное перекрытие между тайлами |
| `width` | `INT` | Результирующая ширина полного холста |
| `height` | `INT` | Результирующая высота полного холста |
| `tile_cols` | `INT` | Количество колонок тайлов в сетке |
| `tile_rows` | `INT` | Количество строк тайлов в сетке |
| `tile_count` | `INT` | Общее число тайлов ($cols \times rows$) |
| `latent_w` | `INT` | Ширина в латентных координатах ($\div 8$) |
| `latent_h` | `INT` | Высота в латентных координатах ($\div 8$) |
| `info` | `STRING` | Подробная текстовая сводка по сетке и параметрам |
| `warnings` | `STRING` | Список предупреждений (узкие края, нехватка VRAM, перегруз) |
| `latent` | `LATENT` | Масштабированный латент холста |
| `latent_tiles`| `LATENT` | Нарезанный пакет латентов тайлов |
| `layout` | `FilTileLayout` | Словарь координат тайлов для передачи в `FiL Tile Assembly` |

---

### 3.2. Математика планировщика сетки (`common/tile_calc.py`)

1. **Равномерное распределение шага (`Step Redistribution`):**
   Обычный наивный тайлер берет шаг $\text{step} = \text{tile\_size} - \text{overlap}$ и на последнем тайле получает тонкий остаток (например, полоску в 30px).  
   В `FiL Tile Calc` шаг пересчитывается равномерно по всему холсту:
   $$\text{cols} = \max\left(1, \lceil \frac{W - \text{overlap}}{\text{tile\_w} - \text{overlap}} \rceil\right)$$
   $$\text{step}_w = \frac{W - \text{tile\_w}}{\text{cols} - 1} \quad (\text{если } \text{cols} > 1)$$
   Все тайлы на 100% сохраняют полный размер $\text{tile\_w} \times \text{tile\_h}$, а краевые тайлы никогда не обрезаются черными полями.

2. **Профили VRAM (`AUTO_PROFILES`):**
   - `Low VRAM (<=6GB)`: тайл 512px, перекрытие 64px, жесткая экономия.
   - `Balanced (8-12GB)`: тайл 768px - 1024px, перекрытие 96px, оптимально для большинства карт.
   - `Quality (16GB+)`: тайл 1024px, перекрытие 128px, высокая стабильность генерации.
   - `Ultra Detail (24GB+)`: тайл 1280px - 1536px, перекрытие 160px для флагманских GPU.

---

## 4. Спецификация интеграции с LiteGraph и UI Регистрация

### 4.1. Регистрация в TypeScript (`frontend/src/nodes2/nodes/`)

Оба узла регистрируются через `registerFilNodeDef`:
```typescript
registerFilNodeDef({
  type: "FiLUltimateUpscale",
  component: UltimateUpscalePanel,
  // Политика сокетов: "linked" скрывает сиротские невидимые точки
  socketPolicy: "linked",
  // Начальный габарит ноды в редакторе
  defaultSize: [360, 520],
  minSize: [320, 400],
});

registerFilNodeDef({
  type: "FiLUpscaleTileCalc",
  component: UpscaleTileCalc,
  socketPolicy: "linked",
  defaultSize: [420, 560],
  minSize: [360, 440],
});
```

### 4.2. Исключение скрытых сокетов (`WidgetSockets`)
В `UltimateUpscalePanel.vue` и `UpscaleTileCalc.vue` используется хук `useWidgetSockets`:
```typescript
const { setFieldEl, isLinked } = useWidgetSockets(props.state, ULTIMATE_UPSCALE_SOCKET_INPUTS);
```
- Если параметр соединен проводом (link) в графе ComfyUI, соответствующий виджет в UI автоматически дизейблится и подсвечивается тултипом:  
  *«Driven by the connected input — disconnect it to edit here.»*
- Если провод отключен, управление мгновенно возвращается интерактивному виджету.

---

## 5. Полный чеклист тестирования и верификации (Testing Matrix)

Для поддержания стандарта 100% каждый компонент покрывается автотестами:

### 5.1. Backend Python Тесты (`tests/test_ultimate_upscale.py`, `test_upscale.py`, `test_upscale_diffusion.py`)
1. **Тест контрактов схемы (`test_schema`):**
   - Проверка наличия всех 14 входных виджетов в `FiLUltimateUpscale`.
   - Проверка наличия 20 выходов в `FiLUpscaleTileCalc`.
2. **Тест геометрии и перекрытия (`test_geometry`):**
   - Проверка, что при любом разрешении шаг сетки делится на 8 / 64.
   - Проверка, что перекрытие `overlap` корректно ограничивается половиной размера тайла ($\le \text{tile\_size} / 2$).
3. **Тест обхода и шахматного порядка (`test_chess_traversal`):**
   - Проверка распределения индексов на четные и нечетные в `get_tile_traversal_indices`.
4. **Тест бесшовного сшивания (`test_seamless_stitching`):**
   - Матрица весов Косинуса суммируется в единицу на перекрытиях.
   - Коррекция каналов (`Match Overlap Means`) предотвращает скачки экспозиции.
5. **Тест граничных случаев (`test_edge_cases`):**
   - Подача пустого тензора (`None`) $\rightarrow$ возврат безопасной заглушки без падения.
   - Изображение меньше одного тайла $\rightarrow$ безопасный процессинг в один тайл.

### 5.2. Frontend Vitest Тесты (`frontend/tests/`)
1. **Тест рендеринга виджетов:**
   - Проверка отображения всех строк с `inline-label`.
   - Проверка отсутствия дублирующих вкладок в `UpscaleTileCalc.vue`.
2. **Тест двустороннего связывания:**
   - Изменение значения в UI обновляет `node.widgets[i].value` и `filState`.
3. **Тест сборки фронтенда:**
   - Выполнение `npm run build` без ошибок типизации TypeScript (`vue-tsc`) и бандлинга Vite.

---

## 6. Резюме для разработчика

При необходимости пересоздать или расширить узлы:
1. **Бэкенд:** Реализация находится в [node_ultimate_upscale.py](file:///d:/AI/ComfyUI-Easy-Install/ComfyUI/custom_nodes/FiL_Design_ImageMind/nodes/node_ultimate_upscale.py), [node_upscale.py](file:///d:/AI/ComfyUI-Easy-Install/ComfyUI/custom_nodes/FiL_Design_ImageMind/nodes/node_upscale.py) и движке [upscale_diffusion.py](file:///d:/AI/ComfyUI-Easy-Install/ComfyUI/custom_nodes/FiL_Design_ImageMind/common/upscale_diffusion.py).
2. **Фронтенд:** Визуальные компоненты находятся в [UltimateUpscalePanel.vue](file:///d:/AI/ComfyUI-Easy-Install/ComfyUI/custom_nodes/FiL_Design_ImageMind/frontend/src/components/nodes/UltimateUpscalePanel.vue) и [UpscaleTileCalc.vue](file:///d:/AI/ComfyUI-Easy-Install/ComfyUI/custom_nodes/FiL_Design_ImageMind/frontend/src/components/nodes/UpscaleTileCalc.vue).
3. **Дизайн:** Строго следовать правилам `inline-label`, нативным степперам ComfyUI и политике скрытия пустых сокетов `socketPolicy: "linked"`.
