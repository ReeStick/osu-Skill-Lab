# M3 — Feature Engineering и расширяемые теги

Status: In progress; versioned difficulty, offline gameplay and local pattern research implemented
Date: 2026-10-26

Scope refined 2026-12-19: ADR-0012, общий каталог и объяснимый поиск по участкам.

[Инструкция по реализации вычислителя и исследованию spaced streams](003-engine-and-patterns.md)
раскрывает пункты 3 и 4 HANDOFF. Выполнение отмечается в TASKS и devlog.

## Согласованные требования к M3

- Official total/component difficulty/pp, раздельные семейства и score context.
- Проект providers/dependencies, tag definitions/bundles и компактных assignments.
- Мягкий target 30 s, раздельные timings и отдельная будущая GPU capability.
- Границы хранения и unknown/partial semantics — ADR-0008.

## Критерии реализации

- [x] Runtime queue и отдельный CPU worker: configurable capacity 1..32, default 1.
- [x] Общий queue для разных capacities, bounded prefetch/import/CPU slots и recovery tests.
- [x] Offline circle-series detector с versioned parameters, совместными
  фильтрами и synthetic contrast cases, smoke локального корпуса.
- [x] Измерять серии по интервалам в мс независимо от записи BPM у кругов.
- [x] Offline gameplay/segment/visual v2 с fixed mods/rate, slider trace/tail
  context и decayed load; pattern v2 проверен на новых группах. Исследование
  выявило пропуски на независимых указаниях на время.
  [Отчёт](../experiments/2026-12-20-pattern-v2.md).
- [x] Экспериментальный профиль v3 и поиск по выраженности в /lab (0010).
- [ ] Проверить spaced-stream candidates на независимых публичных фрагментах;
  effective geometry, контрпримеры и сравнение с BPM/SR baseline.
- [x] Первый каталог с evidence по участкам и переходом в checksum-verified
  preview. [Профиль, storage и search](../architecture/catalogue-segments.md).
- [x] Выбрать и проверить ревизии для первого NoMod difficulty adapter; reading отсутствует в standard этого порта.
- [x] Реализовать provider provenance/identity и typed difficulty migration.
- [x] Проверить актуальный reading-capable engine и score-dependent performance
  через отдельный .NET 10 reference. [Контракт](../architecture/current-engine.md).
- [x] Проверить поддерживаемые mods/score scenarios, components и coexistence
  версий на явном CLI и в PostgreSQL. Автоматический runtime 2026 — будущая интеграция.
- [ ] Подключить registry/profile planner с versioned dependencies и capability checks.
- [x] Offline timing/geometry provider на базе official effective positions, synthetic tests.
- [ ] Первый детерминированный тег: definition revision, scope/evidence и sparse coverage semantics.
- [ ] Stage result/status: partial, unsupported, deferred_budget; бюджет не заменяет lease/timeout.
- [ ] PostgreSQL persistence, дедупликация и сохранение старых версий.
- [ ] Benchmark representative inputs: p50/p95/p99, throughput, memory, cold/warm и stage timings.
- [ ] Документация, devlog и локальные проверки затронутых сценариев.

GPU inference/training и качество ML не заявляются реализованными в M3 без
конкретной модели, данных и отдельного проверяемого среза. Их контракт учитывается
заранее; classification rollout относится к M4. 30 s — ориентир, не уже измеренный SLA.

Контракты: [metric-evolution](../architecture/metric-evolution.md),
[tag-pipeline](../architecture/tag-pipeline.md),
[ADR-0008](../adr/0008-extensible-tags-and-compute-budget.md).
Первый runtime срез: [runtime-workers](../architecture/runtime-workers.md),
[ADR-0009](../adr/0009-worker-concurrency.md).
