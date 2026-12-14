# FiL Two-Stage Sampler: результаты исправлений

## 13 декабря 2026 · ручной режим

В рабочей копии на базе `ead50fc3` два новых случая падали до правки. После исправления все 43 теста `tests/test_two_stage_sampler.py` прошли. Расписание и сэмплирование в новых тестах подменены.

- `test_zero_negative_applies_only_when_stage2_is_active` проверяет число вызовов обнуления и фактический negative при 0% и 100%. Вызов выполняется только при активном втором этапе.
- `test_report_explains_state_steps_and_dimensions` включает 0% с resize. Теперь `stage1_latent_is_clean` определяется состоянием `clean`. Состояние `input` не гарантирует чистый latent.

После перезапуска основного ComfyUI 0.48.0 на :8188 проверены оба края через /prompt на RTX 4080. Граф из docs/workflows адаптирован для короткой проверки Krea2 RAW и Turbo, по 3 шага, вход 256×256, цель 384×384, zero_negative_stage2 включён.

| Переход | Этап | Состояние / clean | Выход | Задание |
| --- | --- | --- | --- | --- |
| 0% | 2 | input / false | 384×384 | 16aee4a7-529e-4269-87bd-aa781daea493 |
| 100% | 1 | clean / true | 256×256 | 298d6c1f-7047-46b0-b0ae-8a4dbe7544ef |

Графы и отчёты сохранены в D:/AI/Outputs/ImageMind_accept_20261213/stage_*. Проверка относится к маршрутизации и размерам. Сопоставление качества с Auryg не повторялось.

## Исторические результаты

Дата: 2026-10-02. Реализация обновлена в worktree и установленной копии ImageMind.
После перезапуска владельцем проведена GPU-приёмка на основной ComfyUI :8188.
Функциональные проверки PASS; полная пиксельная эквивалентность FAIL.
FiL дополнительно совпал со штатной цепочкой ComfyUI на проблемном seed 42,
512x512 и 768x768, включая промежуточный и конечный latent. Низкоуровневая
причина отличий исходного узла остаётся открытой; полная эквивалентность с ним
не обещается.

## Изменения

1. Убрана IMAGE-заглушка 1x1. Без VAE возвращается ExecutionBlocker только
   на четвёртом выходе; report сообщает unavailable_no_vae. С VAE — decoded.
2. Глобальный preview_method меняется только при создании callback каждого
   этапа и восстанавливается до сэмплинга, включая ошибки создания callback.
3. Проверка latent больше не полагается на равенство классов. Сравниваются
   каналы, dimensions, spatial downscale и представительские process_in/out.
   Это структурная проверка; произвольная пара моделей не объявляется проверенной.
4. Krea 2/Wan21 single-frame native latent поддерживается без упаковки/распаковки
   на стороне узла. Multi-frame video остаётся вне текущей задачи.
5. Report дополнен полными и выполненными шагами, индексами, диапазонами sigma,
   именованными width/height, pixel size, resize_ignored, состоянием первого latent.
6. Подсказки объясняют полные расписания, отсутствие VAE и fallback preview.

Имена входов, node_id и порядок четырёх выходов сохранены.
Дополнительные поля JSON report добавлены без удаления прежних полей.

## Проверки

| Проверка | Статус | Граница доказательства |
|---|---|---|
| 78 целевых Python-тестов | PASS | Логика, real V3 executor, IMAGE blocker, повторный SaveImage после подключения VAE, ошибки decode |
| Настоящие callback/previewer Wan21 | PASS | Кадры обоих этапов на тестовых latent; auto/none и TAESD fallback |
| Restore preview при ошибке/прерывании | PASS | Настройка восстановлена до sample call |
| Frontend build и typecheck | PASS | Обе копии собраны из собственных текущих исходников |
| Contract generation и bundle hash | PASS | Статические и сгенерированные контракты согласованы |
| Live CPU ComfyUI object_info | PASS | Установленный node зарегистрирован с прежними четырьмя выходами |
| Реальная Krea 2 Raw/Turbo генерация новой версии | PASS | 19 основных workflow и дополнительные диагностические генерации на RTX 5070 Ti Laptop |
| Preview в пользовательском браузере | PASS (owner) | FiL сообщил: preview работает, 2026-10-02 |
| Сравнение с Auryg при одинаковом preview=none | PARTIAL / FAIL parity | Совпали пиксельно 4 из 6 пар; превосходство качества не доказано |
| Точный CUDA peak VRAM | NOT RUN | Поллинг system_stats в runner не заменяет точный profiler |
| Cache/повтор fixed seed на реальной модели | PASS | Повторный реальный FiL-инференс воспроизвёл результат; отдельный повтор Auryg использовал cache |

Тесты с контролируемыми sample/decode не являются доказательством GPU-инференса
реальных весов. Ни улучшение качества, ни ускорение пока не заявляются.

## GPU-результаты после перезапуска

Доказательства установленной копии:
`backups/2026-10-02_114924_two_stage_gpu/`:
`results.json`, `analysis.json`, `acceptance_summary.json`, дополнительные
`*_results.json`, API workflow и диагностические скрипты. Изображения:
`D:/AI/Outputs/two_stage_acceptance/`.

- PASS: все 19 основных workflow завершились успешно, IMAGE имеет ожидаемые
  512x512 / 768x768; batch сохранил два изображения; mask сохранился и отработал.
- PASS: 0% выполняет 8 шагов второго этапа, 100% — 52 шага первого;
  resize при 100% игнорируется и это отражено в report. Обычный переход: 10+6 шагов.
- PASS: реальные кадры preview поступают по WebSocket; дополнительный тест
  no-VAE подтвердил тип binary event 1 (PREVIEW_IMAGE). none не отправляет кадров.
  Число полученных пакетов не является строгим счётчиком всех выполненных шагов:
  runner прекращает чтение после появления history и может не дочитать буфер.
- PASS: без VAE выход image блокирует SaveImage своей ветки; отдельный VAEDecode
  выходного latent продолжает работать. Report: unavailable_no_vae.
- PASS: повтор с тем же seed и тем же preview воспроизводится; повтор исходного
  узла отдельно подтвердил cache sampler/decode/save без новой GPU-генерации.
- PARTIAL: исходная матрица FiL auto / Auryg none дала 5/6 точных совпадений.
  Дополнительное сравнение при одинаковом none дало 4/6; seed 42 отличается
  в обоих размерах. Его повтор подтвердил воспроизводимость различий.
- FAIL: полная пиксельная эквивалентность с исходным узлом не подтверждена.
  Смена auto/none меняет результат для части проверенных seed. Низкоуровневая
  причина не установлена; не приписывать её автоматически INT8 или preview-коду.
- Среднее серверное время после прогрева при none: 512x512 — FiL 17.93 с,
  Auryg 18.26 с; 768x768 — FiL 21.01 с, Auryg 20.67 с. Три seed, один prompt,
  одна пара моделей. Практически одинаковая скорость; ускорение не заявляется.
- NOT RUN: точный CUDA peak,
  GPU-прерывание активного задания и live-загрузка старого UI workflow.

Открытый пункт: локализовать различие FiL/Auryg на seed 42 и влияние смены
preview, прежде чем обещать полную эквивалентность. Узел выполняет рабочую
генерацию, но статус полной сравнительной приёмки остаётся PARTIAL.

## Подготовленная GPU-приёмка

В `backups/2026-10-02_two_stage_hardening_112649/acceptance_workflows/`
экспортированы 19 API workflow: warmup обоих узлов, три seed в двух размерах
для FiL/Auryg, 0/100%, batch, noise_mask и fixed-seed repeat.

Выбраны реально установленные компоненты:

- Krea2/RAW/krea2RawInt8_v10.safetensors
- Krea2/krea2_turbo_distill_r256.safetensors
- Krea2/qwen3vl_4b_fp8_scaled.safetensors
- Wan2_1_VAE_fp32.safetensors

Полный identity manifest и исторический workflow находятся в worktree-бэкапе:
`models.json`, `baseline_user_api.json`. Исторический workflow содержит другие
настройки и не заменяет matched baseline. Тестовый нейтральный prompt записан
в экспортированных workflow; пользовательские рабочие промпты не изменены.

Для повторного запуска при пустой очереди:

```bat
tools\check_two_stage_live.bat --output backups\two_stage_acceptance_after_restart
```

Нужна новая папка вывода: runner не перезаписывает предыдущие результаты.
Он проверяет новую schema, не перезапускает сервер, не прерывает очередь,
отказывается добавлять следующий тест при занятой очереди и сохраняет частичные
результаты. Кадры фиксируются по websocket packets; browser appearance остаётся
отдельной проверкой. Pixel SHA256 исключает PNG metadata. Время включает graph
execution; cached/cold/warm результаты нужно разделять при анализе.

## Бэкап и откат

Исходные файлы перед этими исправлениями сохранены в обеих копиях проекта:
`backups/2026-10-02_two_stage_hardening_112649/`.

Для отката восстановить исходники и `frontend/dist` из бэкапа по тем же
относительным путям. Не заменять целиком установленный проект: в нём есть
несвязанные изменения владельца. Новые файлы этой работы:

- tools/check_two_stage_live.py
- tools/check_two_stage_live.bat
- docs/TWO_STAGE_HARDENING_RESULTS.md

При полном откате удалить только эти новые файлы. План вернуть из бэкапа.
В установленной копии `docs/TWO_STAGE_SAMPLER.md` создан в этом этапе, потому
что до переноса его там не было; для полного отката установленной копии удалить
также этот файл. Worktree-инструкция существовала и сохранена в его бэкапе.

Документы до этой приёмки сохранены в обеих копиях:
`backups/2026-10-02_115308_two_stage_acceptance_docs/docs/`.
Для отката только документов скопировать три .md по их прежним путям.

## Continued diagnostics (2026-10-02)

Owner confirmed browser preview works. Local PNG pixel hashes match the stored
API records, excluding a file/download mismatch. A CPU trace of both helpers
passed six pairs: sigma tensors, noise, intermediate input tensors, and sampling
parameters match. The inference kernel was mocked; this does not prove real GPU
latent equality. Evidence: cpu_trace.py and cpu_trace_results.json in the GPU folder.
Next diagnostic: shared_checks.py runs both nodes in one graph and saves their
latent tensors, separating sampling from VAE decode. Submission was refused while
the owner queue was busy; no owner job was interrupted.
Document backup: backups/2026-10-02_121936_two_stage_diagnostics/docs/.
Restore the three saved .md files to docs/ to undo this documentation update.

## Native-reference acceptance (2026-10-02)

- PASS: two uncached FiL nodes with equivalent inputs produced identical latent
  and image; the same check passed for two upstream nodes.
- PASS: shared Raw-only model, without Turbo LoRA, produced equal FiL/upstream latent.
- PARTIAL: PyTorch attention produced equality in one pair but failed resize and
  further comparisons. It is not a verified remedy and is not recommended as one.
- PASS: FiL stage1_latent matched native KSamplerAdvanced with steps=52,
  end_at_step=10, CFG=3.5, euler/simple. At resize, return_with_leftover_noise=disable
  gives the clean low-resolution estimate; otherwise it is enable.
- PASS: native stage 2 (BasicScheduler=8, SplitSigmas=2, SetFirstSigma=
  0.8825066685676575, SamplerCustom euler/CFG=1) matched FiL's final latent exactly.
  Without resize it carries leftover noise. At 768x768 it uses LatentUpscale bislerp
  and fresh seed42 noise. Both native comparisons have max absolute difference 0.
- The no-resize native second-stage inference ran fresh against saved/cached
  first-stage data. The resize workflow executed FiL and the native reference
  fresh; its execution events are saved. This is not a full multi-checkpoint audit.
- In these reference tests, the upstream final latent differed. This does not
  establish the low-level cause or universal superiority of either node. It does
  remove evidence for changing FiL's sampling algorithm solely to match upstream.

Evidence: native_reference_analysis.json, backend_diagnostics_final.json,
shared/twins/raw/pytorch/stage1/stage2/native_resize *_results.json and API graphs
in backups/2026-10-02_114924_two_stage_gpu/. The original snapshots are retained.
A final standalone example submission was refused while the owner queue was busy.

Ready-to-load UI example: workflows/FiL_Two_Stage_Krea2.json; matching API graph:
workflows/FiL_Two_Stage_Krea2.api.json. This example retains the model's existing
attention backend. Widgets round-trip to API inputs and links match live schema.
Browser import/layout has NOT RUN status. Core/sampler code was unchanged during
this diagnostic stage; no restart is needed. Experimental PyTorch examples were
archived under the documentation backup because the hypothesis did not hold.

Current backup: backups/2026-10-02_123901_two_stage_backend_diagnostics/docs/.
Restore the three saved documents to docs/ to undo this documentation update.
The two new standard workflow JSON files can be removed for a full artifact rollback.
