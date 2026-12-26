# 2026-12-26 — Cutstreams v9

Сравнены пять голов на границе регулярной серии, произвольные
пятинотные окна и обратный переход wide→tight. На 23 закреплённых
сложностях, 12 новых mapsets и шести синтетических примерах принято
первое правило: оно добавляет подтверждённые участки, сохраняя
доступный контекст. Второй вариант дал ложный одиночный пик между
соседними широкими шагами. Для reverse ещё нужна семантическая
проверка. [Измерения и сравнение](../experiments/skill-audit.md#cutstreams-v9--одиночный-пик-на-границе-серии).

Обновлены `gameplay-pattern-candidates/9` и
`basic-difficulty-segments/10`. 387/387 exact snapshots complete,
по 372 локальным и 15 official checksum-verified входам.
27 новых пятинотных участков на 14 входах, 130 уникальных голов;
основные теги всех 387 прежние, семь прочих детекторов сохранили
диапазоны. На Bookmaker [Corrupt The World] (2479479) Cutstreams
0.000005→8.022507% сложности, шесть новых эпизодов проверены прямым
расчётом по координатам. На We Could Get More Machinegun (2664322)
добавлены два участка перед слайдерами. Illegal Paradise не подтвердил
пропуск относительного пика. Семантические ошибки по-прежнему
отдельная задача, статистический P/R всех тегов не измерен.

## Проверки

- `pytest tests/unit/test_skill_patterns.py -q` — 33 passed;
  `pytest tests/unit -q` с pinned .NET 8 — 442 passed, 3 skipped.
  `pytest tests/unit/test_official_engine.py -q` с pinned .NET 10
  — 3 passed после повторного запуска (первый запуск с нужным
  SDK при нагрузке Docker дал timeout в одном тесте).
- `pytest tests/integration/test_segments.py tests/integration/test_migrations.py
  tests/integration/test_batch_worker.py::test_batch_and_upload_share_completed_snapshot -q`
  — 7 passed на PostgreSQL _test и RabbitMQ.
- `ruff check src tests/unit/test_skill_patterns.py`, `ruff format --check`
  на тех же путях, `mypy` — PASS.
- `.tools/lab-qa/recompute_v9.py` — два прохода после перезапуска
  Docker (84 завершённых сохранены, затем 303 оставшихся), 0 ошибок
  итогового replay. Host timeout временно установлен в 30 с.
- `docker compose build api`, `docker compose up -d --no-build --wait
  api dispatcher worker` — PASS, образ a2b5024dd01f, rollback
  8f5292796eeb. Все сервисы работают, 339/339 актуальных сложностей.
  Live выдачи по восьми тегам: 120 Jumps, 59 Linear Jumps,
  19 Slider Jumps, 71 Streams, 19 Spaced Streams, 5 Cutstreams,
  108 Bursts, 25 Spaced Bursts. Старые расчёты сохранены.
- Live Chromium: поиск Bookmaker, карточка, развёрнутые примеры
  Cutstreams, сравнение v8/v9 (0→8.02%). Скриншот
  `.tools/lab-qa/cutstream-v9-bookmaker.png`. UI не изменялся.

Файлы игры читались без изменений. Следующий приоритет — Slider Jumps
и Spaced Bursts, затем независимая оценка основных тегов.
