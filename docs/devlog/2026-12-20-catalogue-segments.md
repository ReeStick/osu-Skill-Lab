# 2026-12-20 — Сегменты в каталоге и timeline

Пункт TASKS после исследования pattern v2. Реализован профиль
`catalogue-segments/1` с identity и миграцией 0009. Хранятся bounded scalar
windows и отдельно candidate spans. В worker процесс передаётся включённый
reference, очередь закрепляет полный профиль. Old jobs сохраняют прежнюю
identity. В Docker сборку добавлен закреплённый .NET 8 reference. Native
запуск требует путь к DLL. Поиск SQL принимает все условия на одной строке,
возвращает один ранний match на difficulty и coverage. `/lab` показывает
график и список участков, включая seek после checksum-verified attachment.
[Контракт](../architecture/catalogue-segments.md).

## Проверки

- Целевой pytest с isolated PostgreSQL 17, RabbitMQ 4 и `OSU_REFERENCE_DLL`:
  `tests/integration/test_segments.py tests/integration/test_migrations.py tests/integration/test_analysis_persistence.py tests/integration/test_batch_worker.py::test_batch_and_upload_share_completed_snapshot`.
  21 passed, одна ошибка в проверке списка byte/JSON столбцов: новые таблицы
  отсутствовали в перечислении introspection. После добавления таблиц целевой
  повтор этого теста 1 passed. Проверены failure recovery, concurrent repeat,
  coexistence, same-window AND, coverage, upload и три профиля batch delivery.
- Локальный реальный корпус: 33/33 complete snapshots, 5620 windows,
  4553 candidates. От получения готовых байтов до commit в отдельной тестовой
  БД wall time 16,57 с для всего корпуса, p50 0,418 с и max 1,993 с на карту.
  Исходники и массивы объектов не сохранялись.
- `node --test tests/web/*.test.mjs`: 12 passed. `node tests/web/workbench-browser.cjs`
  с `NODE_PATH=.tools/browser-qa/node_modules` и installed headless shell 1243:
  PASS, включая поиск по candidate, показ coverage, seek 2200 мс, reset,
  прежние сценарии и ширины 1280/768/390/320. Сначала отсутствовал ожидаемый
  Playwright binary 1248, установленный Chrome завершился на старте. Рабочий
  проверенный headless shell находился в локальном browser cache.
- Сборка .NET 8 Linux `docker build --target geometry-builder --tag osu-skill-lab:segment-geometry-qa .`
  прошла locked restore и publish. Общая сборка и проверка Linux API
  продолжены в этом же сеансе; итог фиксируется вместе с проверкой обмена.

Рабочий Compose и пользовательская БД не изменялись. Следующий пункт TASKS —
проверка формата импорта/экспорта коллекций. Качество тегов v2 ещё не подтверждено.
