# 2026-12-20 — Аудит и экспериментальный поиск скиллсетов v3

По согласованному плану проверили восемь типов кандидатов, сохранили v2,
добавили v3 и агрегацию по карте. [Отчёт](../experiments/2026-12-20-skill-search.md)
фиксирует пропуски и распределения. Повторный аудит v2: 23/23 закреплённых
difficulty, 13/15 дополнительных; два файла старых форматов отклонены.
33/33 локальные карты v2, 5620 окон, 4553 кандидата.
Новый проход v2/v3: 57/68 публичных difficulty, остальные 11 unsupported_version.
Положительная выборка и неполное независимое ревью ограничивают выводы о
качестве. В TASKS оставлены задачи дальнейшей проверки, включая ошибки Signal,
cutstream и slider jump. Публикация подтверждённых тегов пока открыта.

## Проверки

- `pytest -q --tb=short` с обоими reference DLL, PostgreSQL и RabbitMQ на
  изолированных портах: первый полный прогон 490 passed, 1 failed (проверка
  перечня таблиц миграции ожидала схему 0009). Добавлено ожидание map_skills.
- Повтор: 489 passed, 2 failed на ожиданиях сценариев batch cancel during
  download и worker capacity. Целевой повтор обоих сценариев, миграций,
  test_segments, test_skill_patterns и test_skill_quality: **10 passed**.
  Причина двух таймаутов окончательно не установлена. Непрерывный полный
  зелёный прогон после нового теста не зафиксирован.
- Ruff check, format --check (233 файлов), mypy (143 файлов) — pass.
- Node web tests: 12 passed. Chromium browser smoke: PASS с синтетическим API,
  включая новый поиск, timeline и seek. Дополнительно `tests/web/skill-live.cjs`
  против настоящего Uvicorn/изолированного PostgreSQL: PASS upload v14,
  ranked linear jump, checksum preview и seek 1000 ms.
- Docker build `--tag osu-skill-lab:skill-v3-qa` завершился успешно.
  Рабочий Compose был обновлён к моменту следующей проверки; API healthy,
  `/lab/api/skills/search?skill=stream&limit=1` вернул map-skill-ranking/1,
  1/35 покрытых сложностей. Рабочая БД в этом сеансе агентом не менялась.
- Собственные временные контейнеры ecb74ac17686… и 1f90b80ee7c1…
  остановлены (созданы с --rm). После проверки ссылок из всех контейнеров
  удалён собственный дублирующий QA image 8bc4ee060ac0…; рабочий local и
  предыдущие catalogue-qa/difficulty-qa сохранены. Пользовательские карты
  и volumes не очищались.
- Инструкции для владельца: [manual-skill-test](../architecture/manual-skill-test.md).
