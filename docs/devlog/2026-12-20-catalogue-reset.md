# 2026-12-20 — Каталог и классификация v6

Владелец переориентировал продукт на поиск готовых сложностей с объяснением
основных тегов. /lab переделан, ручная разметка, редактор правил, ML,
исследовательский экран и коллекции удалены. API, тесты удалённых функций,
одноразовые скрипты, старые отчёты и дубли документации перенесены в Git history.
Таблицы и миграции сохранены. uv lock/sync убрали семь пакетов ML.

Миграция 0011 сохраняет покрытие уникальных нот. Порог тега 20%, минимум
пять нот. Семейства Jumps, Streams, Bursts и пять подтипов. Каталог,
совместные фильтры, карта с причинами и таймкодами, версия и сравнение.
Непроверенные загрузки остаются вне каталога; mirror preview проверяет
SHA-256. Старая история доступна. Предыдущий runtime: 1/35 карт с
map-skill-ranking/1, без автоматического тега целой карты.

## Живой результат

- v4: минимальная длина и покрытие. v5: более медленные широкие jump.
  v6: относительный одиночный пик cutstream. Все 23 закреплённые публичные
  v14 сложности успешно пересчитаны. [Аудит](../experiments/skill-audit.md)
  содержит выборочные участки всех восьми типов и контрасты, без
  использования обсуждений моддинга.
- Пересчитаны 33 извлечённых локальных файла, предоставленный Signal
  и 23 публичные сложности: 57/57 complete в v6. Один недостающий
  source-backed input повторно получен через /imports/hinamizawa/658127.
  Из 34 локальных файлов 11 прошли official checksum, 23 получили 404
  при первой проверке. Все 23 публичные сложности прошли сверку.
  Каталог 35/35 актуальных. Jumps 9, Linear 1, Streams 7, Bursts 6,
  Slider Jumps 2, Spaced Streams/Spaced Bursts/Cutstreams 0.
- CENSORED!! [XXX!!], analysis 27: Jumps 10.63% (v4) → 20.24% (v5/v6),
  основной тег появился. Kislorod, analysis 191: Cutstreams 0 → 1.53%,
  семь локальных пропусков исправлены, тега карты нет. Signal [Clarity Pool]
  остаётся без основного тега. Оставшиеся вопросы в TASKS.

## Проверки

- uv lock && uv sync --locked — PASS; ruff check, format --check,
  mypy — PASS.
- pytest -m "not integration" с pinned .NET 8 и .NET 10 reference:
  411 passed. .NET 10 reference после удаления CollectionProbe
  успешно собран (12 предупреждений nullable, 0 ошибок).
- pytest tests/integration/test_segments.py tests/integration/test_migrations.py
  tests/integration/test_batch_worker.py::test_batch_and_upload_share_completed_snapshot
  — 6 passed, реальные PostgreSQL и RabbitMQ на финальной v6.
  Отдельный перезапуск broker recovery test и проверка типизированной
  схемы (test_actual_schema_has_only_digest_bytes_and_configuration_json)
  — PASS.
- Полный pytest был запущен до последних изменений, имел несколько failure
  и прерван после PostgreSQL recovery; полного успешного интеграционного
  прогона нет. В одном целевом прогоне был SQL label collision в каталоге,
  исправлен, повторный тест PASS. Повторный запуск финальной версии
  после recovery прошёл (6 passed выше).
- node --test tests/web/*.test.mjs — 4 passed;
  node tests/web/catalogue-browser.cjs — PASS synthetic и live Chromium.
  Live дополнительно: keyset pagination 35/9/7 без дублей,
  просмотр checksum-verified DEAFHEAVEN и seek, сравнение CENSORED!! v4/v6
  и Kislorod v5/v6, импорт beatmap ID и локального .osu через UI.
  /lab/research и /lab/api/tags возвращают 404.
- docker compose up -d --build --wait api dispatcher worker — PASS,
  /health/ready 200. Фактически удалены старые неиспользуемые образы
  4e73b7f8849d и 2c37b01b5b08; текущий 834c47040586 и rollback
  e67c137ed81a сохранены. Volumes, пользовательские файлы и история БД
  не удалялись. На диске C обнаружено около 1 ГБ свободного места;
  PostgreSQL кратковременно был в recovery и затем восстановился.

Порог и определения требуют независимой проверки на полноценной выборке.
Три подтипа пока имеют пустую поисковую выдачу. Массовое наполнение
Ranked оставлено следующему этапу после приёмки.
