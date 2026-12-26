# Хранение и идентичность

PostgreSQL 17, SQLAlchemy async/asyncpg, Alembic. Источник истины о схеме —
`infrastructure/*models.py` и `migrations/versions`. Миграции запускаются
отдельно, не из startup и не через create_all. Старые миграции и результаты
сохраняются. Полная история прежних решений доступна в Git 1dd3b32.

## Инварианты

- Raw .osu, hit objects, slider paths и timing points существуют только в RAM
  CPU-процесса. `extract-osz` — отдельная локальная подготовка корпуса.
- `beatmap_inputs`: UNIQUE SHA-256 точных bytes (32 байта), MD5 (16 байт,
  неуникальный индекс), byte size, format/ruleset, metadata_parser_version,
  file metadata/claimed IDs. Один claimed ID может иметь несколько редакций.
  Повтор того же SHA-256 не перезаписывает metadata. Игнорируемые строки файла
  также входят в hash.
- `analysis_results`: UNIQUE (input_id, algorithm_version, parser_version,
  configuration_sha256), исходные settings и typed basic-raw/1. Пустое
  наблюдение — NULL, измеренный ноль — 0.
- `osu_beatmap_matches`: один cache на input_id, official MD5 проверяется
  приложением до upsert; более старое fetched_at не заменяет новое.
  `identity_status` выводится из наличия match. File metadata остаётся отдельно.
- `beatmap_sources`: UNIQUE (input_id, provider, requested_beatmap_id,
  adapter_version, metadata_schema_version); обновление только при не более
  старом file_fetched_at. Receipt сверяется с hashes и file claims.
  Источник зеркала не является official match. GET/list читает sources отдельно
  от пагинации. [Источники](osu-api.md).
- `difficulty_snapshots`, `performance_snapshots` и сегментные snapshots
  имеют собственные configuration identity, status и typed values.
  PP зависит от score/scenario и связанного difficulty snapshot.
  [Difficulty](difficulty-runtime.md), [official PP](current-engine.md).
- `segment_snapshots`, `segment_windows`, `segment_candidates`,
  `map_skill_coverage` хранят компактные измерения, границы и теги;
  [контракт каталога](catalogue-segments.md). 0010 — историческое map_skills,
  0011 — note coverage, 0012 — is_main, 0013 — difficulty share, 0014 — axis.
- `analysis_batches`, `analysis_jobs`, `provider_budgets` —
  [durable batch](batch-processing.md). Job хранит последнее состояние,
  pins, lease, retry и результат, без payload/raw files.
- Исторические lab_tags, lab_label_events, lab_rules, lab_models,
  lab_model_examples и artifacts (0006) сохраняются, runtime разметки/ML удалён.

## Версии и транзакции

Canonical JSON: sort_keys=True, separators=(",", ":"), allow_nan=False,
SHA-256 UTF-8. Identity включает input checksum, reader/algorithm,
provider/engine/package/upstream/adapter/schema и применимые параметры
(ruleset, mods, clock rate, score). Время вычисления — отдельное поле.
При смене смысла, единицы, формулы или provider создавать новую версию/поле.
Неизвестная upstream revision остаётся неизвестной. External API cache
имеет versioned provenance, отдельный от локального вычислителя.
Typed columns для результатов, ограниченный JSONB только для конфигурации
(basic configuration ≤4096 bytes); не сохранять массивы объектов или feature blob.

CPU завершается до транзакции. Application открывает session.begin(),
repository не делает commit. Input, result, source записываются атомарно;
ошибка откатывает все новые строки. Конкурирующие операции используют
отдельные сессии, INSERT ON CONFLICT DO NOTHING RETURNING id и отдельный
SELECT при конфликте (READ COMMITTED). FKs ON DELETE RESTRICT.
Уникальность защищает сохранение; CPU может повториться. Result commit
и job success — отдельные транзакции, повтор после crash переиспользует identity.

Для нового расчёта нужны точные .osu bytes с исходным SHA-256. Сохранённые
измерения позволяют совместимую переклассификацию, но не восстанавливают файл.
Тесты на PostgreSQL _test в отдельных схемах: test_analysis_persistence,
test_migrations, test_segments и test_batch_worker. Команды в [README](../../README.md).
