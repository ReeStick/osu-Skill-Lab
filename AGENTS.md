# Инструкции для работы над osu! Skill Lab

## Сначала восстановить контекст

Прочитайте этот файл, `TASKS.md`, `ROADMAP.md`, релевантные документы в
`docs/architecture/`, ADR и последнюю запись devlog. Проверьте `git status` и
последние коммиты. Не перезаписывайте чужую незавершённую работу.

## Назначение и ограничения

Сервис анализирует osu!standard. Разделяйте измеряемые признаки, эвристический
skill profile и контекстные турнирные слоты; difficulty и PP — отдельные величины.
Текущий объём определяется `TASKS.md`. Не переходите к следующему milestone,
пока не выполнены критерии текущего или владелец явно не изменил объём.

Модульный монолит, `src/osu_skill_lab`. HTTP — в `api/`, внешние адаптеры —
в `infrastructure/`. Добавляйте `domain/`, `application/`, `analysis/`, `workers/`
по мере появления работающего кода. Алгоритмы не зависят от FastAPI и ORM.
Длительные CPU-расчёты не выполняются в event loop HTTP. Версионируйте
алгоритмы, параметры и входные данные; не выдавайте эвристики за измерения.

Reader `.osu` целевой: metadata/settings, timing points и hit objects.
Медиа, storyboard и hitsounds не входят в его назначение. Не расширяйте его
до полного игрового decoder без отдельного сценария. Сырой input и effective
gameplay values различаются; контракт в `docs/architecture/osu-parser.md`.

Входные байты и массивы объектов нужны только на время расчёта. HTTP сейчас
обрабатывает `.osu` в RAM, без файлов; в PostgreSQL сохраняются fingerprint
входа, ограниченная metadata и versioned scalar results. Не добавляйте
постоянное хранение исходников/объектов без нового сценария. Малый JSONB —
только конфигурация; признаки — типизированные столбцы. IDs файла считаются
непроверенными claims до сверки с внешним источником. См. ADR-0003 и database.md.
Локальный исследовательский корпус `tests/unlabeled_osu_maps` и результаты
offline extraction принадлежат пользователю; сервис не должен удалять их
как свои временные upload-файлы.

При выборе метрик сначала сверяйтесь с официальным difficulty/performance code
и релизами osu!, затем с поддерживаемой ревизией выбранного port/binding.
Difficulty, score-dependent pp и будущие собственные признаки имеют отдельные
контракты. Версия wrapper не заменяет engine/upstream revision; обновление
вычислителя не перезаписывает старые результаты. План семейства/adapter/schema
versions и расширения столбцов — `docs/architecture/metric-evolution.md`, ADR-0004.
Первый внешний расчёт реализован с provenance/identity и миграцией
0007_difficulty. Для новых вычислителей применять тот же контракт, не
назначать выдуманные версии API-данным.
Official 2026.1204.0 / .NET 10 доступен через explicit `inspect-official`,
миграция 0008 поддерживает Reading и отдельные PP snapshots по score context.
Raw strains временные. Runtime по-прежнему rosu-pp 2025; перед интеграцией
нового engine проверить зависимые версии и advisories. См. current-engine.md.

M3 учитывает отдельный каталог versioned tag definitions/bundles и assignments:
новый тег не требует столбца, новые числовые признаки остаются типизированными.
Rule/model outputs не смешиваются с measurements/skill profile/турнирными слотами.
Архитектурный ориентир — 30 s processing wall time от готового input до commit,
мягкий, не hard timeout; queue/acquisition и полная latency измеряются отдельно.
GPU — будущая capability отдельных stages после профилирования, не обязательная
зависимость CPU-сервиса. Контракт пока проектный: `docs/architecture/tag-pipeline.md`,
ADR-0008. Не создавать пустой framework/DDL или объявлять ML/GPU работающими заранее.
Первый runtime срез использует общую очередь M2 и configurable CPU worker:
`OSU_LAB_WORKER_CONCURRENCY=1..32` (default 1), CLI `worker --concurrency N`.
Capacity согласована с prefetch/import/CPU slots; provider budget остаётся общим.
NoMod difficulty подключён через существующий CPU worker. Tag/GPU ещё впереди.
См. `docs/architecture/difficulty-runtime.md`, `docs/architecture/runtime-workers.md`, ADR-0009.

Offline gameplay/segment/visual v2 поддерживают fixed mods/rate, slider trace/tail
и decayed load. Pattern v2 проверен на закреплённых новых mapset groups,
выявлены пропуски по независимым таймкодам. Голоса за gameplay-теги являются
слабыми положительными указаниями по difficulty. Отсутствие голоса — unknown;
для качества локальных тегов нужны независимые диапазоны и контрпримеры.
Runtime `catalogue-segments/1` сохраняет scalar windows и отдельные candidate
spans (0009). Поиск и timeline в `/lab` действуют для NM; старые jobs
сохраняют profile identity. Native `OSU_LAB_SEGMENT_REFERENCE_DLL` опционален,
Docker содержит reference .NET 8. См. `docs/architecture/catalogue-segments.md`,
`docs/experiments/2026-12-20-pattern-v2.md` и `docs/architecture/skill-analysis.md`.

Владелец согласовал ранний M4 workbench `/lab`: append-only human labels,
immutable tag definitions/rules и logistic baseline на basic-raw features.
Это отдельный сценарий от автоматических M3 tag providers; M3/M4 не закрыты.
Предпросмотр работает в browser Web Worker, train — отдельный CPU process,
один admission slot/API process, не durable training queue. Не превращать
прогнозы/unsure/unreviewed в ручные negative labels. Контрольные set groups
исключены из train; interactive control не является final test.
`0006_label_lab` хранит scalar metadata/lineage и bounded rule JSONB config;
малые неисполняемые model artifacts — в отдельном каталоге/Compose volume,
не карты/feature matrices. См. `docs/architecture/label-workbench.md`, ADR-0010.

osu! API сверка явная: `POST /analyses/{id}/verify-osu`. Lookup отправляет только
checksum; file IDs не являются fallback. Выбранная metadata хранится отдельно
в `osu_beatmap_matches`, статус `checksum_match` означает наблюдение MD5 на
`fetched_at`, не гарантию текущей редакции. Claims и features не обновляются.
`OSU_LAB_OSU_CLIENT_ID/SECRET` опциональны вместе; не печатайте credentials,
OAuth responses или `docker compose config` с секретами. Нет eager OAuth на старте.
Лимиты official HTTP/cache действуют на один процесс: перед масштабированием
verify-osu нужен общий бюджет запросов. Hinamizawa использует общий PostgreSQL
pacing/cooldown для API/workers. Контракт: `docs/architecture/osu-api.md`.

Первый прикладной сценарий M2 — batch import через явно выбранные sources.
Проект: `docs/architecture/batch-import.md`, ADR-0006. Mirror metadata/download
не подменяют официальный `verify-osu`; бюджеты/cooldowns источников отдельные.
Первый срез уже работает: `POST /imports/hinamizawa/{id}`, один HTTP import с
ожиданием результата, source observations в `beatmap_sources`.
Batch уже работает: POST/GET `/analysis-batches`, Idempotency-Key UUID, per-item
states/cancel, PostgreSQL outbox/leases, RabbitMQ dispatcher и worker. Raw bytes
только RAM; retry повторяет GET с observed SHA-256 pin. Disk staging не создаётся.
Контракты: `docs/architecture/batch-processing.md`, ADR-0007. Автоматического
official→mirror fallback нет; sources по-прежнему выбираются явно.

## Основной UI после переработки 2026-11-01

Владелец согласовал map-first `/lab` и browser `.osu` preview. Старые эксперименты
в `/lab/research`; current-profile каталог имеет отдельный paginated/search endpoint.
Исходники/audio только в RAM браузера, checksum обязателен перед просмотром.
Approximate preview не считать стабильным gameplay decoder. При изменениях UI
проверять `node --test tests/web/*.test.mjs` и browser smoke из tests/README.md.
Новые события получают group partition в UI, существующие сохраняют прошлую роль.
Контракт: ADR-0011; старое описание выше относится к исследовательскому срезу.

## Приоритет аналитики с 2026-12-19

ADR-0012 уточняет ADR-0004/0008/0010/0011: общий каталог и глубокие скиллсеты
с проверяемыми определениями, локальными измерениями и evidence по участкам.
Опора на official difficulty code и независимые публичные примеры/контрпримеры;
личные коллекции не определяют общие скиллсеты. Массовую human-разметку и ML
пока не развивать. Существующий workbench и append-only история сохраняются.
Для фактических интервалов использовать `inspect-intervals` (NoMod, круги).
`inspect-patterns` воспроизводит ранний фильтр по длительности 1/4 доли.
Обе команды исследовательские. Не присваивать stream/jump по делению,
BPM файла или длине серии. Для кругов проверять одинаковые времена при
записи BPM ×2 и ×0,5 и разную геометрию при одинаковых интервалах.
Совместные критерии поиска проверяются на одном сегменте. Первый engine
закреплён и проверен на upstream 2025; SR/aim/speed хранятся отдельно от
basic features. Offline `inspect-geometry` использует official stacked
positions/radius. Строгий spaced-stream фильтр пропускает публичные
кандидаты. Offline `inspect-circle-windows` проверяет расстояния и повороты
локально и возвращает таймкоды кандидатов. При проверке по gameplay-тегам
учитывать голоса на конкретной difficulty, отсутствие тега считать неизвестным.
Разбор джампов 260 BPM и пропуска на Cry Thunder — в
`docs/experiments/2026-12-19-circle-windows.md`.
Уточнение владельца от 2026-12-20: сначала базовые локальные измерения,
затем исследование критериев разделения джампов/стримов и актуальной PP.
`inspect-gameplay` использует `gameplay-transitions/2` с отношениями
последовательных интервалов, знаковыми углами и effective slider traversal.
Geometric tail gap и official minimum jump time имеют разные контракты.
См. `docs/architecture/gameplay-measurements.md`.
`inspect-segments` и `inspect-visual` добавляют числовые признаки с
полуоткрытыми областями `[start_ms, end_ms)`. Окна сохраняют контекст
отношений только при поддержке головами внутри окна, а визуальные
наблюдения учитывают будущие видимые головы. Occupied time — объединение
интервалов объектов, длительное отсутствие начала объекта не означает
паузу. См. `docs/architecture/local-segments.md`.
Коллекции предназначены для обмена подборками. `/lab` собирает MD5 в RAM
вкладки, API чтения/lookup/export работает без сохранения коллекций и labels.
Legacy collection.db и ZIP для штатного desktop lazer importer проверены
реальным official importer в изолированном Realm. Missing/ambiguous MD5
сохраняются в подборке; не подменять их IDs. См. collection-exchange.md.
Текущий список TASKS закрыт. Открытые критерии M3/M4 остаются в milestone docs.

## Команды из корня

```text
uv sync --locked
docker compose up -d --wait db
uv run --locked alembic upgrade head
uv run --locked uvicorn osu_skill_lab.main:create_app --factory --reload
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
uv run --locked osu-skill-lab extract-osz tests/unlabeled_osu_maps
uv run --locked osu-skill-lab inspect-osu data/unpacked_osu_maps --recursive
docker compose up --build --wait api dispatcher worker
```

Сначала скопируйте `.env.example` в `.env`, если файла ещё нет. Не затирайте
существующий `.env`. Интеграционные тесты требуют переменную процесса
`OSU_LAB_TEST_DATABASE_URL`, БД с суффиксом `_test`, права создания схем;
инструкция в README. Без переменной они skip, это не проверка PostgreSQL.
RabbitMQ delivery tests дополнительно требуют `OSU_LAB_TEST_RABBITMQ_URL`;
без неё соответствующие проверки skip, это не проверка broker.

В исходной среде Windows `git.exe` доступен по
`C:\Program Files\Git\cmd\git.exe`, но отсутствовал в PATH. Вспомогательный uv
установлен в `.tools/Scripts/uv.exe`; `.tools` игнорируется и не является частью сборки.
При использовании этого uv задавайте `UV_CACHE_DIR=.tools/uv-cache` и
`UV_PYTHON_INSTALL_DIR=.tools/python` (абсолютные пути относительно корня).
Проверьте актуальность этих сведений: среда может измениться.

## Очистка Docker-образов

После успешной пересборки и проверки запуска удаляйте устаревшие образы этого
проекта, чтобы они не накапливались на диске. Перед удалением проверяйте image ID,
принадлежность проекту и ссылки из всех контейнеров, включая остановленные.
Сохраняйте образы, используемые API/dispatcher/worker и другими контейнерами,
а также один предыдущий рабочий образ для отката. При неудачной сборке или
неподтверждённом запуске рабочие образы не удаляйте.

Очистка должна быть адресной: только проверенные ненужные image IDs этого проекта,
без принудительного удаления. Не применяйте глобальный prune и не удаляйте чужие
образы, контейнеры или volumes. PostgreSQL, RabbitMQ, model artifacts и
пользовательские данные не входят в очистку образов. Фактически удалённые образы
и недоступные проверки отмечайте в devlog соответствующего этапа.

## Дисциплина изменений

- Выполняйте небольшой законченный объём, объясняйте существенные компромиссы.
- Пишите осмысленные тесты поведения; для БД используйте PostgreSQL.
- В локальных проверках запускайте тесты затронутых модулей и сценариев.
  Не повторяйте независимые неизменённые unit-тесты при настройке `.env`
  или изменениях документации. Полный прогон нужен при обоснованных сквозных
  изменениях или в CI; живую проверку интеграции проводите целевым сценарием.
- Миграции — Alembic, транзакции завершаются явно в use case; не добавляйте
  `create_all()` на старте и не выполняйте автоматический commit в зависимости HTTP.
- Обновляйте `uv.lock` при изменении зависимостей; проверяйте `uv sync --locked`.
- После существенного этапа обязательны devlog, `TASKS.md`, при необходимости
  CHANGELOG, milestone и ADR. Пишите реальные команды и результаты, включая
  ошибки и недоступные проверки. Никогда не выдумывайте успешные проверки,
  эксперименты, метрики качества или подтверждённые гипотезы.
- Devlog описывает процесс, CHANGELOG — возможности продукта. Исследования
  оформляются в `docs/experiments/` с baseline, данными и ограничениями.
- Секреты, токены, реальные загруженные карты и персональные данные не коммитить.
  Синтетические небольшие fixtures допустимы. Не доверять входным путям и именам.
- Делайте небольшие осмысленные локальные коммиты. Push и публикация требуют
  разрешения пользователя. Не меняйте Git identity без согласования.

## Поиск карт по скиллсету (v3)

Профиль catalogue-segments/2 и миграция 0010 вычисляют экспериментальное
ранжирование восьми паттернов в NM. Качество по реальным фрагментам остаётся
открытым. Смешанные карты участвуют в нескольких выдачах, score — эвристика.
Ранее принятые v2 jobs сохраняют профиль; old snapshots доступны по identity.
Текущий план в TASKS.md, [проверка](docs/architecture/manual-skill-test.md)
и [исследование](docs/experiments/2026-12-20-skill-search.md).
