# Changelog

Здесь отражаются возможности продукта. Процесс разработки — в `docs/devlog/`.

## Unreleased

### Added

- Экспериментальный поиск по скиллсету карты в `/lab` (NM), ранжирование
  по покрытию, длине и повторяемости паттернов, переход к evidence.
  Профиль v3 и миграция 0010 сохраняют предыдущие версии результатов.

- Подборки в `/lab`: сбор MD5 из каталога, импорт collection.db, отображение
  совпадений и отсутствующих карт, экспорт legacy collection.db и ZIP для
  desktop lazer importer.
- Миграция 0009, сохранение локальных окон и исследовательских candidate
  spans, versioned search и интерактивный таймлайн в `/lab` с checksum-verified seek.
  Docker image включает pinned .NET 8 reference для CPU workers.
- `inspect-pattern-candidates` v2 с таймкодами, локальными интервалами,
  геометрией дуг, bursts, cutstream и wide slider-involved transitions.
  Исследовательские кандидаты и coverage доступны в offline JSONL.

- `inspect-official` для official 2026.1204.0 с Reading, локальными object
  strains и PP для заданного score context. Миграция 0008 и явное сохранение
  новых difficulty/performance snapshots.

- Gameplay/segment/visual v2 поддерживают EZ, HR, HD, DT, HT, постоянный
  clock rate, геометрический контекст путей слайдеров и decayed load state.

- Offline `inspect-segments` с локальными агрегатами, относительным ритмом
  и занятостью времени по произвольным диапазонам и окнам.
- Offline `inspect-visual` и `inspect-segments --include-visual` для
  измерений видимости голов, плотности и геометрических наложений.

- Offline `inspect-gameplay`: относительные интервалы, знаковые углы,
  effective slider traversal, расстояния от хвоста до цели и movement
  preprocessing закреплённого upstream. Выход с таймкодами и распределениями.

- Offline-команда `inspect-circle-windows` находит кандидаты в джампы, стримы
  и spaced streams. Для каждого участка доступны таймкод, число кругов,
  скорость, расстояния и повороты.

- Версионированный NoMod difficulty snapshot в upload, mirror import и batch:
  SR, aim, speed, flashlight, slider_factor, max_combo, provenance и статус.
  Миграция `0007_difficulty`. Upstream 2025-10-13.
- Offline `inspect-geometry`: эффективные позиции и радиусы official
  preprocessing, серии кругов, частота переходов, spacing и углы с
  совместными фильтрами.

- CLI `inspect-intervals` измеряет регулярные серии кругов по времени в мс
  независимо от записи BPM. В отчёте есть границы и расстояния в пикселях.

- Offline `inspect-patterns`: серии кругов с quarter-beat intervals, временными
  границами и совместными фильтрами по длине, BPM и median raw spacing.
  Результаты JSONL содержат версию, параметры и SHA-256 исходника.

- Основной `/lab` переработан вокруг выбранной карты: локальный preview с checksum,
  playback/seek/speed/audio, теги и отдельная последовательная проверка тега.
- Полный paginated/search каталог совместимых анализов. Предыдущие аналитика,
  правила и обучение сохранены в `/lab/research`.
- Автоматический выбор train/validation для новых групп в основном UI; ранее
  сохранённые роли и append-only история решений остаются неизменными.

- Два вида `/lab`: аналитика с локальными вкладами метрик и мини-гистограммами,
  отдельная разметка нескольких тегов кликом/drag-and-drop, выбор difficulty справа.
- Светлая и спокойная тёмная темы; настройки и обучение свёрнуты, сохранённая
  совместимая версия правила/порога восстанавливается при загрузке.
- Локальный `/lab`: ручная разметка тегов, история/undo, контрольная выборка,
  ползунки правила, версии и быстрый Web Worker preview без повторного анализа карт.
- Обучаемый logistic baseline в отдельном CPU-процессе, train-only preprocessing,
  исключение контрольных сетов, immutable model artifacts и lineage до label events.
- Migration `0006_label_lab` и отдельный Compose volume для JSON artifacts моделей.
- Worker concurrency 1..32 через env/CLI: общая runtime queue, bounded consumer
  prefetch, параллельные imports/CPU slots и возврат unacked jobs при остановке.
- Долговечные пакеты `POST/GET /analysis-batches`, Idempotency-Key, per-item status,
  checksum pins и cancel; RabbitMQ dispatcher/worker с leases и ограниченными retry.
- Общий Hinamizawa pacing/cooldown в PostgreSQL, RAM-only input с SHA pin на retry.
- Hinamizawa metadata batch adapter и `POST /imports/hinamizawa/{beatmap_id}`:
  raw download с checksum/SHA pin, независимая provenance, cache и source limits.
- Явная сверка сохранённого анализа с osu! API: OAuth public lookup по checksum,
  отдельная metadata, статус `checksum_match`, cache/rate limits и сетевые ошибки.
- REST-анализ `.osu`: `POST /analyses`, чтение результата и список с пагинацией.
- 22 базовых scalar features: counts, red BPM, start span, интервалы и raw
  расстояния heads с математическим контрактом `basic-raw/1`.
- Компактные PostgreSQL metadata/results, версии и checksums; атомарная
  дедупликация повторных и конкурентных сохранений.
- Ограниченная обработка входа в RAM и CPU-процессах, без сохранения файлов;
  контролируемые ошибки размера, формата, перегрузки и доступности.
- Аналитический reader osu!standard v14: difficulty settings, timing points,
  circles/sliders/spinners и CLI `inspect-osu` с JSON-сводками и ошибками по строкам.
- Offline CLI `osu-skill-lab extract-osz`: ограниченное извлечение `.osu`,
  checksums и manifest, повторная проверка без перезаписи существующих результатов.
- Основа API с `GET /health/live`, `GET /health/ready`, OpenAPI и Swagger UI.
- Валидируемые настройки окружения, async-пул PostgreSQL и управление сессиями.
- Alembic baseline, локальный Docker Compose и отдельный запуск миграций.
- Проверки качества, тесты и CI для Python 3.12 и PostgreSQL.
- Документация архитектуры, ADR, roadmap и постоянный журнал разработки.
