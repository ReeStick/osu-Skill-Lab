# 2026-12-20 — Обмен подборками и итоговая проверка TASKS

После каталога сегментов (`f35ada9`) реализован обмен legacy collection.db
по точному MD5, сбор подборок в RAM вкладки `/lab`, импорт с выбором коллекции,
lookup matched/missing/ambiguous, standalone collection.db и ZIP для штатного
desktop lazer importer. Ссылки на закреплённые версии upstream и Fumen,
формат, параметры и UI сценарий описаны в [контракте](../architecture/collection-exchange.md).

## Совместимость и реальные проверки

- Сверены исходники `LegacyCollectionImporter`, `LegacyImportManager`,
  `SerializationReader` официального релиза 2026.1215.0-lazer и NuGet 2026.1204.0:
  содержимое трёх файлов одинаково. Получен upstream test fixture 473 bytes,
  version 20200907, SHA-256 в контракте, две коллекции (1 и 12 MD5),
  roundtrip обеих успешен.
- `.tools/dotnet10/dotnet.exe build tests/reference_current/OsuCurrentReference.csproj`
  с locked restore и прежними путями output/intermediate — успешно.
  NuGet audit снова сообщил о прежних транзитивных advisories AutoMapper и
  ImageSharp; присутствуют CS8632 прежнего reference. Новый probe использует
  настоящий LegacyImportManager и LegacyCollectionImporter, временный Realm.
- `pytest -q --tb=short tests/unit/test_collection_file.py tests/integration/test_collections.py`:
  9 passed. Проверен actual lazer folder import три раза с объединением
  трёх уникальных MD5, Unicode-имя, invalid/truncated format, PostgreSQL checksum
  lookup, неопределённые и неоднозначные revisions, binary export, отсутствие
  label events. GUI игры и пользовательский Realm не затрагивались.
- Полная Python suite с обоими reference DLL, .NET 10, тестовыми PostgreSQL
  17 и RabbitMQ 4: первый прогон 477 passed/10 failed. Старые mock/wrapper
  тесты CPU/worker ожидали прежний вызов без опции сегментов или нового
  пути reference. Обновлены mocks, обёртки и ожидания, сами проверки
  concurrency и recovery сохранены. Повтор **487 passed, 53,82 с, без skip**.
- `node --test tests/web/*.test.mjs`: 12 passed. Browser smoke через локальный
  `chromium_headless_shell-1243`: после добавления collection сценария выявлены
  CommonJS имя `exports` и недоступность нижних элементов расширенных панелей
  из-за fixed-height sidebar; исправлены имя и прокрутка. Повтор PASS,
  включая import/resolve/export с missing MD5, segment search и seek,
  checksum preview и размеры 1280/768/390/320.
- Финальные `ruff check .`, `ruff format --check .`, `mypy` прошли
  (222 форматируемых файла, 134 source files mypy).

## Linux runtime

Собран и проверен отдельный QA образ с official .NET 8 reference. Первая
portable publish включала native assets для всех платформ (1,17 GB image).
В Linux image оставлены RID assets целевой amd64/arm64 и общие Linux/Unix.
Оптимизированный образ около 768 MB. В тестовой БД `health/ready` 200,
аналитический fixture с намеренно некорректными исходными полями вернул
failed segment status, корректный synthetic jumps — complete (353,6 мс).
В оптимизированном образе synthetic series → complete (334,9 мс),
timeline 2 окна / 1 кандидат, search 200 и coverage 35/36, export ZIP 200,
read 200 и checksum resolve matched/missing. Контейнеры подняты в отдельной
QA сети, рабочие Compose и пользовательская БД не переписаны.

Финальная сборка `docker build --tag osu-skill-lab:catalogue-qa .` с
`uv sync --locked --no-dev --no-editable` успешна. Image ID
`4e73b7f8849d09cc68331805c2e81dd4b3023d6332eae0ce176fcc82c3238000`,
768443522 bytes. В изолированном API `health/ready` 200, четыре web assets
побайтово совпадают с локальным кодом. Новый synthetic jumps обработан
за 319,76 мс segment stage, 2 окна / 1 кандидат; export 200, resolve
matched/missing. В предыдущей оптимизированной сборке с тем же backend
запущены worker и dispatcher, RabbitMQ показал один consumer очереди
`osu.analysis-items.v1`, capacity 1.

Удалены созданные для проверки контейнеры, тестовая сеть и их временные
данные (PostgreSQL tmpfs и отдельный anonymous RabbitMQ volume). После
проверки ссылок всех контейнеров, включая остановленные, адресно удалены
четыре промежуточных QA image IDs: `28aa27031b75…`, `cc0715d1a048…`,
`65c79b661f89…`, `95c8d00e67a1…`. Финальный `catalogue-qa`, ранее имевшиеся
`local`, `difficulty-qa`, PostgreSQL/RabbitMQ images сохранены. Миграция 0009
проверена на тестовых схемах и отдельной БД. Push и применение к рабочей
БД не выполнялись.
