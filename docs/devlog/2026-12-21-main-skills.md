# 2026-12-21 — Основные навыки v2

Этап 1 завершён. `map-skill-coverage/2` выбирает лидеров по
целочисленным счётчикам уникальных голов. Минимум 10% и отставание
≤10 п.п. применяются к каждому основному семейству/навыку. Подтипы
сравниваются только внутри родителя, выбранного основным. Реестр
навыков и политика входят в configuration identity. Сейчас активны
три семейства и пять подтипов v6. Сквозная группа проверена на
синтетических данных и будет заполнена при внедрении детекторов.

Миграция 0012 хранит is_main для каждой версии. API и /lab используют
это поле в списках, фильтрах, карточках и сравнении. Старые
snapshot rows и прежние правила сохранены. Команда
`reclassify-catalogue` переносит только полностью совместимые
сохранённые окна и candidates в новую identity, переоценивая
покрытие по существующим диапазонам. Группы и пороги будущих
детекторов будут версионироваться тем же способом.

## Рабочий каталог

- До обновления 339/339 актуальных public inputs. После миграции
  создано 387 совместимых snapshots, включая внепубличные; повтор
  команды создал 0. После переключения 339/339 актуальных.
- Независимый расчёт целочисленных условий по старым покрытым головам
  совпал с API для всех 339 карт. 128 сменили набор тегов, 118
  остались без основных тегов.
- Проверены все восемь поисковых выдач, включая keyset pagination
  (размер 19), отсутствие дублей и сортировку по покрытию/ID.

| Тег | v1 | v2 |
| --- | ---: | ---: |
| Jumps | 68 | 105 |
| Linear Jumps | 7 | 17 |
| Slider Jumps | 5 | 22 |
| Streams | 43 | 53 |
| Spaced Streams | 1 | 3 |
| Cutstreams | 0 | 1 |
| Bursts | 52 | 108 |
| Spaced Bursts | 0 | 13 |

Remote Control [Max Control!], analysis 182, Jumps 22.696% и
Bursts 19.539% ранее имела только Jumps, теперь доступна в обеих
выдачах. Все windows, candidates и покрытые головы для обеих
версий идентичны. Signal [Clarity Pool], analysis 109, Bursts
10.006333% теперь получает тег, Stream 7.98% и Jumps 5.763%
остаются в деталях. NEWGROOVEORDER, analysis 350, максимальное
покрытие 9.990485% оставляет карту без основного тега. HONESTY
с 66.436% Streams и 14.946% Jumps остаётся Streams.

## Проверки

- `pytest -m "not integration"` с pinned .NET 8 и .NET 10 reference
  — 424 passed, 63 deselected.
- `pytest tests/integration/test_segments.py tests/integration/test_migrations.py`
  — все четыре проверки прошли в целевых прогонах. Новый тест
  проверяет повторную классификацию, сохранение локальных строк,
  восстановление main membership после downgrade/upgrade и поиск по
  исторической/активной версии. Первый запуск из stdin завершил upload
  тест с BrokenProcessPool (Windows spawn), повтор через
  `python -m pytest` в отдельном процессе PASS.
- `pytest tests/integration/test_batch_worker.py::test_batch_and_upload_share_completed_snapshot`
  — 3 passed, PostgreSQL и RabbitMQ. Полный интеграционный набор
  на данном этапе не запускался.
- `ruff check .`, `ruff format --check .`, `mypy` — PASS.
- `node --test tests/web/*.test.mjs` — 4 passed;
  `node tests/web/catalogue-browser.cjs` — PASS synthetic/live.
  Проверены карточки трёх указанных карт, фильтр Bursts, объяснение,
  предыдущая версия и таймкоды. Скриншоты до/после в локальном
  `.tools/lab-qa/main-tags-{before,after}-{remote,signal,below}.png`.
- `docker compose build api`, миграция, reclassify-catalogue и
  `docker compose up -d --no-build --wait api dispatcher worker`
  — PASS, /health/ready 200. Образ текущий 93feb7b0a1ef,
  rollback 834c47040586. На C осталось около 50.6 GB.

## Начало этапа 2

[Диагностика Spaced Streams](../experiments/skill-audit.md#диагностика-spaced-streams-21-декабря-2026)
подтверждает локальное исчезновение коротких (5–9 голов) spaced
сегментов внутри длинных Streams. Семь публичных карт с проверенным
SHA-256 и синтетический контроль. Возможный прирост на трёх
известных картах составляет 0.4–1.6 п.п.; этих исправлений
недостаточно для достижения порога 10%. Требуется проверка
самого определения spacing и границ родительских Streams.
Кандидатные алгоритмы на данном этапе не изменялись.
