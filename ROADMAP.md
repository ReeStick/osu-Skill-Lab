# Roadmap

Этапы проходят последовательно, кроме явно согласованных владельцем срезов.
Ранний workbench M4 реализован до завершения M3. С 2026-12-19 основной приоритет —
аналитический движок и общий каталог с объяснимыми результатами по участкам.
Развитие массовой разметки и ML отложено.
План не означает, что функционал реализован.

| Этап | Результат и критерий приёмки | Состояние |
| --- | --- | --- |
| 0 — Project Foundation | Установка по lock, API, реальная БД, миграции, тесты, CI, документация | Завершён 2026-10-25; CI настроен |
| 1 — Beatmap Analysis MVP | Локальная `.osu` → проверка входа → измеряемые признаки → сохранённый результат через REST | Завершён 2026-10-25; вход временный, metadata и результаты постоянные |
| 1a — osu! API integration | Metadata/identity загруженной карты, checksum verification, OAuth, cache/rate limits | Завершён 2026-10-25; живая сверка и повторное чтение проверены |
| 2 — Batch Import & Background Processing | Пакет ID → mirror metadata/raw files → RabbitMQ/worker → результаты по каждому элементу; retry и временные исходники | Завершён 2026-10-26: durable jobs, retry/cancel, shared mirror budget; живой batch проверен |
| 3 — Feature Engineering | Versioned difficulty components, локальные признаки, паттерны, объяснимый поиск по сегментам | В работе. NoMod runtime upstream 2025, typed segment snapshots, поиск и timeline. Offline gameplay/visual v2, current official Reading/strains/PP с явной persistence. Pattern v2 выявил пропуски, качество тегов открыто |
| 4 — Skill Classification | Общие определения глубоких скиллсетов, независимые примеры, оценка ошибок, поиск и профиль с evidence, обмен коллекциями | Ранний research workbench и сбор/обмен подборками работают; классификация и качество ещё не подтверждены |
| 5 — Tournament Pool Classification | Контекст турнира, multi-label слоты, история разметки, поиск | Не начат |
| 6 — Public Release | Интерфейс, эксплуатация, мониторинг, развёртывание, публичная документация | Не начат |

Точный статус: [TASKS](TASKS.md), критерии [M0](docs/milestones/000-foundation.md)
и [M1](docs/milestones/001-analysis-mvp.md).

## Порядок развития M3–M4

Цель владельца — общие понятия скиллсетов и быстрый обмен подборками.
С 2026-12-20 владелец приоритизировал расширение измеряемых признаков до
дальнейшего подбора границ джампов и стримов и обращения к актуальной PP.
Выбор spaced streams как первого примера и порядок исследовательских работ
ниже — рабочий план. Статус реализации указан в [TASKS](TASKS.md).

| Срез | Проверяемый результат |
| --- | --- |
| M3.0 — Исследовательский baseline | Серии по интервалам в мс, сравнение с фильтром 1/4 доли и basic-raw. Проверка на локальном корпусе |
| M3.1 — Difficulty reference | Проверенная engine/binding/upstream revision, coverage компонентов и локальных strains, provenance и сравнение с official code |
| M3.2 — Gameplay measurements | Effective timing/SV, geometry, sliders, stacking, CS/mods; ритм, серии нажатий и интервалы отдыха |
| M3.3 — Pattern research | Spaced streams и близкие контрпримеры, затем aim/flow, slider transitions, rhythm и reading; анализ распределений и нагрузки по времени |
| M3.4 — Catalogue integration | Реализован первый versioned scalar/segment profile через CPU workers, поиск совместных условий на участке, таймлайн и checksum-verified preview |
| M4.0 — Skill definitions | Независимые публичные примеры и контрпримеры, проверка поиска против BPM/SR baseline и на отдельных mapset groups; объяснимые теги и профиль |
| M4.1 — Collections | Выбор difficulty и обмен подборками через MD5/collection.db реализованы; сохранённые запросы остаются следующей возможностью |
| M4.2 — ML при необходимости | Модель только для конкретной задачи, где проверенные признаки и правила недостаточны; независимая оценка качества |

Первый прикладной результат M3–M4 — поиск быстрых длинных серий и spaced
streams в общем каталоге с выделением конкретного участка и сбором подборки.
Детали и источники — [skill-analysis](docs/architecture/skill-analysis.md),
[ADR-0012](docs/adr/0012-evidence-based-skill-analysis.md).

## Зависимости и границы

- Выбор метрик опирается на официальный код osu! и конкретную ревизию
  вычислителя. До внешних расчётов внедрить [версии и происхождение
  результатов](docs/architecture/metric-evolution.md).
- Долгие расчёты выполняются в CPU-процессах. Для пакетов уже работают
  [очередь](docs/architecture/batch-processing.md) и
  [воркеры](docs/architecture/runtime-workers.md). Исходники временные.
  Повторная обработка требует получения точной версии файла.
- Пользователь явно выбирает [источник](docs/architecture/batch-import.md).
  [Проверка checksum в osu! API](docs/architecture/osu-api.md) выполняется отдельно.
- [Контракт тегов](docs/architecture/tag-pipeline.md) предусматривает версии
  определений, ссылки на участки и явный статус неполного расчёта. 30 секунд
  от готового входа до commit — ориентир для профилирования. GPU рассматривается
  после измерений.
- Критерии этапов — [M3](docs/milestones/003-feature-engineering.md)
  и [ранний M4](docs/milestones/004-label-workbench.md).
