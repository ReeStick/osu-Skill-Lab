# osu! Skill Lab

Каталог карт osu!standard с поиском по SR, AR, OD и основным скиллсетам.
Поддерживается формат v14, NoMod. Покрытие паттернов и теги являются
экспериментальной классификацией. Их можно проверить по участкам карты.

[Как мы решаем, за что давать карте тег](docs/tag-analysis.md).
Игровые наблюдения владельца, устройство анализатора, результаты проверок
и порядок работы с тренировкой, тестом и валидацией.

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

Основной тег требует ≥10% сложности в группе и отставания от лидера
≤10 п.п.; паттерн содержит ≥5 нот. «Сравнить версии» показывает историю
расчётов для точных байтов карты. Подробности в контракте каталога.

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

## Проверка Tech и Slider Tech

После сборки .NET 8 reference укажите путь к DLL и к одному файлу v14
или папке с картами. Для обхода подпапок добавьте `--recursive`.

```powershell
$env:OSU_REFERENCE_DLL = ".tools/difficulty-reference/reference-bin/Debug/net8.0/OsuReference.dll"
uv run --locked osu-skill-lab inspect-tech "example.osu" --reference-dll $env:OSU_REFERENCE_DLL
```

Для каждой карты команда печатает одну строку JSON. В `tech` и `slider_tech`
поле `is_candidate` относится ко всей карте. В `examples` доступны до трёх
участков даже ниже порога. Внутри каждого `window` показывает пять голов,
время в мс и признаки срабатывания. Расчёт экспериментальный, только NoMod,
без записи в БД и изменений выдачи /lab.

Флаг `--macro` добавляет к прежнему отчёту [сравнение Tech](docs/experiments/tech-16.md)
на окнах из 25 голов. В `macro_tech` решение относится только к Tech.
Примеры содержат границы фразы и её пика, признаки движения и отдельные
оценки повторяемости ритма и формы. Доля сложности учитывает только
прошедшие проверку центральные переходы.

```powershell
uv run --locked osu-skill-lab inspect-tech "example.osu" --macro --reference-dll $env:OSU_REFERENCE_DLL
```

## Контракты

- [Каталог и теги](docs/architecture/catalogue-segments.md)
- [Спецификация навыков и план развития классификации](docs/architecture/skill-taxonomy.md)
- [Парсер, raw признаки, локальные архивы](docs/architecture/osu-parser.md), [effective geometry и окна](docs/architecture/gameplay-measurements.md)
- [Difficulty](docs/architecture/difficulty-runtime.md), [официальный PP](docs/architecture/current-engine.md)
- [БД и версии](docs/architecture/database.md), [batch и worker](docs/architecture/batch-processing.md)
- [Импорт и official checksum](docs/architecture/osu-api.md)
- [Текущие задачи](TASKS.md), [направление](ROADMAP.md), [проверка навыков](docs/experiments/skill-audit.md), [devlog](docs/devlog/README.md)

Прежние подробные контракты, ADR и отчёты доступны в Git 1dd3b32;
старые workbench-исследования — до 061cb07.
