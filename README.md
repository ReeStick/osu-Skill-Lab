# osu! Skill Lab

Каталог карт osu!standard с поиском по SR, AR, OD и основным скиллсетам.
Поддерживается формат v14, NoMod. Покрытие паттернов и теги являются
экспериментальной классификацией. Их можно проверить по участкам карты.

## Запуск

В корне проекта, при запущенном Docker Desktop:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build --wait api dispatcher worker
```

Откройте [http://localhost:8000/lab](http://localhost:8000/lab) (или API_PORT из
.env). Каталог показывает сложности, импортированные из зеркала или сверенные
с официальным checksum. Выберите фильтр и карту, раскройте тег и нажмите таймкод.
Предпросмотр использует исходник, загруженный по требованию с проверкой SHA-256,
или выбранный локальный .osu. Для импорта нажмите «Добавить карту» и укажите
beatmap ID либо файл. Успешная загрузка открывает карточку. Для публикации файла
в каталоге нужна настройка пары OSU_LAB_OSU_CLIENT_ID и OSU_LAB_OSU_CLIENT_SECRET.
Без успешной проверки карточка доступна по ID анализа вне поиска. Авторизации
пока нет; сервис предназначен для локального использования.

Основной тег требует от 10% расчётной сложности карты и отставания от
ведущего навыка своей группы максимум на 10 процентных пунктов.
Доля сложности вычисляется по взвешенным секциям Aim и Speed
закреплённого калькулятора SR. Каждый паттерн содержит не менее пяти нот.
В карточке также показано фактическое покрытие нот. Раскройте «Сравнить
версии», если у тех же входных байтов есть несколько расчётов.

Для исторического пересчёта классификации v1 в v2 по доле нот
можно использовать совместимые сохранённые измерения.

```powershell
docker compose run --rm --no-deps api osu-skill-lab reclassify-catalogue
```

Классификация v3 требует strain peaks точной редакции исходного .osu
при первом расчёте; повторите импорт для несовместимого snapshot.

## Разработка

```powershell
uv sync --locked
docker compose up -d --wait db
uv run --locked alembic upgrade head
uv run --locked uvicorn osu_skill_lab.main:create_app --factory --reload
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest
node --test tests/web/*.test.mjs
```

Native runtime требует OSU_LAB_SEGMENT_REFERENCE_DLL для расчёта паттернов.
Docker включает закреплённый .NET 8 reference. Сборка для native описана
в [tests/reference/README.md](tests/reference/README.md).
Интеграционные тесты требуют OSU_LAB_TEST_DATABASE_URL (PostgreSQL,
имя БД оканчивается на _test и есть права создания схем).
Для delivery тестов также OSU_LAB_TEST_RABBITMQ_URL.
Для live расчёта геометрии в тестах укажите OSU_REFERENCE_DLL.
[Browser smoke и fixtures](tests/README.md).

## Контракты

- [Каталог и теги](docs/architecture/catalogue-segments.md)
- [Спецификация навыков и план развития классификации](docs/architecture/skill-taxonomy.md)
- [Парсер](docs/architecture/osu-parser.md), [gameplay](docs/architecture/gameplay-measurements.md)
- [Difficulty](docs/architecture/difficulty-runtime.md), [официальный PP](docs/architecture/current-engine.md)
- [БД и версии](docs/architecture/database.md), [batch и worker](docs/architecture/batch-processing.md)
- [Official checksum](docs/architecture/osu-api.md), [импорт](docs/architecture/mirror-import.md)
- [Текущие задачи](TASKS.md), [направление](ROADMAP.md), [проверка навыков](docs/experiments/skill-audit.md)

История прежних исследовательских этапов доступна через Git.
