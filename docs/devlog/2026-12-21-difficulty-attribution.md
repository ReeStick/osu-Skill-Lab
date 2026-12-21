# 2026-12-21 — Основные навыки по доле сложности

Владелец предложил заменить долю нот на долю формируемой сложности
и привёл Xevel [Extreme]. Реализована политика `map-skill-coverage/3`,
измерение `difficulty-attribution/1`. Используются 400-мс peaks
Aim и Speed из уже закреплённого rosu-pp 4.0.1 (binding 4.0.2).
Проверены raw исходники той же ревизии для алгоритма ранжирования
пиков, уменьшения наиболее сложных секций, rating и SR aggregation.
Алгоритм выделяет долю аддитивной массы внутри нелинейной
агрегации SR; локализация доли внутри 400 мс приближённая.
Подробная формула в [контракте](../architecture/catalogue-segments.md).
Порог 10% и разница с лидером ≤10 п.п. применяются к новой метрике.

Миграция 0013 сохраняет scalar difficulty_share, aim_share,
speed_share по навыку и difficulty_share по участку. Историческая
note coverage и теги сохранены. API, фильтры, ранжирование,
карточка и сравнение версий используют соответствующую метрику.
Объяснение показывает долю нот, доли Aim/Speed и сначала
примеры с наибольшим вкладом. Движок SR, зависимости,
детекторы v7 и локальные границы прежние.

## Рабочий результат

387 полных совместимых v7 snapshots переклассифицированы с точными
исходными байтами (372 локальных, 15 получены через официальный
endpoint и проверены по SHA-256). Для этого использован существующий
native calculator в двух CPU-процессах, сохранённые окна и spans,
новая identity; операция заняла около 60 с. SQL-сверка показывает
0 добавленных/удалённых диапазонов, 0 изменений note counts и coverage,
0 отсутствующих difficulty_share в новых строках навыков или spans.
Рабочий каталог 339/339 актуальных; 148 карт сменили набор тегов,
87 без основного тега. Spaced Streams 3→19, Cutstreams 1→5,
Streams 53→71, Jumps 105→120. Полная таблица и примеры в
[аудите](../experiments/skill-audit.md#атрибуция-сложности-вместо-доли-нот-21-декабря-2026).

Xevel [Extreme], analysis 196, SR 6.12, Spaced Streams 11 из 702
нот (1.57%), 21.46% атрибутированной сложности, из них Aim 12.50
п.п. и Speed 8.96 п.п. Участок 2:08.884–2:09.694.
До изменения карта относилась к Streams и Bursts; после —
Streams (57.02% сложности) и Spaced Streams (21.46%).
Она появилась в выдаче Spaced Streams. HONESTY 52.62%,
RAISE MY SWORD 81.96%, Sidetracked Day 17.25% по этому же подтипу.

## Проверки

- `pytest -m "not integration"` с .NET 8/.NET 10 reference —
  433 passed, 63 deselected. Семь новых unit checks проверяют
  более короткий сложный паттерн, union, aim/speed, пустые
  секции/границу, пересортировку и реконструкцию native rating
  для трёх map-fixtures (abs <1e-8).
- `pytest tests/integration/test_segments.py tests/integration/test_migrations.py
  tests/integration/test_batch_worker.py::test_batch_and_upload_share_completed_snapshot`
  — 7 passed на PostgreSQL и RabbitMQ. Полный интеграционный
  набор не запускался.
- `ruff check .`, `ruff format --check .`, `mypy` — PASS.
- `node --test tests/web/*.test.mjs` — 4 passed;
  `node tests/web/catalogue-browser.cjs` — PASS synthetic/live.
  Скриншоты до/после — `.tools/lab-qa/xevel-notes-before.png`,
  `.tools/lab-qa/xevel-difficulty-after.png`.
- `alembic upgrade head`, локальный replay
  `.tools/lab-qa/reclassify_difficulty.py`, `docker compose build api`,
  `docker compose up -d --no-build --wait api dispatcher worker`
  — PASS. API /health/ready 200, 339/339 актуальных, совпадает
  независимый набор ожидаемых тегов из replay, все 8 фильтров
  проверены с keyset pagination и сортировкой по difficulty_share.
- Повторная обычная подготовка Xevel и HONESTY через Linux API image
  дала те же skill shares с допуском 1e-8. Исторические версии
  и исходные note coverage доступны в сравнении.
- Текущий image 4a164797d45e, rollback c29fb478a25b. Исходные
  файлы игры использовались в режиме чтения.

Качество новой классификации по всему корпусу остаётся предметом
независимой валидации. В частности, проверить влияние равномерного
распределения пика внутри секции и локальных ошибок детектора;
все прежние задачи качества восьми паттернов остаются актуальны.
