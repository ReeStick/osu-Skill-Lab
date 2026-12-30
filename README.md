# osu! Skill Lab

Каталог osu!standard v14 NoMod. Поиск по 58 тегам всей сложности использует
[osu-beatmap-classifier v2 и ансамбль Scoutsu](src/osu_skill_lab/analysis/classifier/NOTICE.md).
Веса поставляются с проектом. Прогнозы эвристические.

## Поиск в /lab

Справа выберите мапсет и сложность. Слева откроются параметры и теги,
в центре появится предпросмотр. Нажатие на тег в карточке добавляет фильтр.
Под названием мапсета видны все ведущие теги v3 его публичных сложностей,
даже когда фильтр скрывает часть карт. Под названием сложности цветом
выделены её ведущие теги, дополнительные теги и прогнозы Scoutsu нейтральны.
У мапсета без ведущих тегов строка тегов пустая.

При SR ниже 4★ в выдаче, поиске по тегам и обзоре остаются только Slider Tech
и Reading. У текущей модели нет Reading. Порог применяется к точному SR NoMod.
Карты остаются в каталоге, счётчик прогнозов учитывает и скрытые расчёты.

По умолчанию сайт группирует карты по мапсету и сортирует по убыванию SR.
В `GET /lab/api/catalogue` укажите `group=set&sort=stars_desc` для того же режима.
Тогда limit задаёт число мапсетов, rows содержит все подходящие сложности
страницы, catalogue_sets — число подходящих мапсетов, set_leaders — их ведущие теги.
Также доступны stars_asc, recent и match. У API сохранены значения по умолчанию
`group=map&sort=match`.

Обложка загружается браузером с assets.ppy.sh по ID мапсета из официальной
сверки или источника импорта. Если загрузка недоступна, остаётся цветной фон.

«Обзор» показывает количество сложностей по стилю и SR во всём публичном
каталоге с актуальным прогнозом и SR. Ячейка 6★ открывает новый поиск
`stars>=6 stars<7` с выбранным тегом. Последняя колонка включает все
карты от 10★. Учитывается исходный SR до округления для показа.

- Введите `stars>=7 ar<10` или откройте «Фильтры» для настройки диапазонов.
  Ползунки обновляют условия в строке. Поиск срабатывает автоматически.
- Ищите по исполнителю, названию, сложности и мапперу. Например,
  `Slomana tag=jumps -tag=tech` или `tag="spaced streams" bpm>=180`.
  Доступны stars (sr, star), ar, od, cs, hp, bpm (максимальный красный BPM)
  и length (секунды между началами первого и последнего объекта).
  Операторы `>`, `>=`, `<`, `<=`, `=`, `==`, `!=`. Пишите их без пробелов.
- Выберите несколько тегов из списка или карточки. Нажатие на выбранный
  тег меняет включение на исключение. Все условия действуют одновременно.
  Jumps, Streams и Bursts включают [подтипы](src/osu_skill_lab/analysis/classifier/__init__.py).
  Без прогноза карта видна только при поиске без тегов.
- Нажатие на «osu! Skill Lab» открывает исходный каталог.

## Пробный поиск по ведущим паттернам

[Ведущие паттерны](http://localhost:8000/lab?scope=primary) и
[Все вхождения](http://localhost:8000/lab?scope=any) работают на картах
с готовым v3. Пример запроса `stars>=5 tag=jumps -tag=bursts`.
В первом режиме исключаются ведущие Bursts, во втором любое вхождение Bursts.
Сортировка «По совпадению» учитывает долю первого положительного тега.
Для API каталога и сводки доступен тот же параметр scope, по умолчанию model.
Доли относятся к механической нагрузке Aim и Speed. На разных семействах
участки могут пересекаться. [Описание и эксперимент](docs/experiments/weighted-roles.md).

Проверить отдельный файл с закреплённой OsuReference.dll без изменения БД
можно командой `osu-skill-lab inspect-skills map.osu --reference-dll OsuReference.dll --compare-nine`.
Флаг добавляет сравнение с сериями от девяти голов.

## Запуск

В корне проекта, при запущенном Docker Desktop:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
docker compose up -d --build --wait api dispatcher worker sync
```

Откройте [http://localhost:8000/lab](http://localhost:8000/lab) (или API_PORT из
.env). Каталог показывает сложности из архива, зеркала или с официальной
сверкой checksum. Выберите фильтр и откройте карточку карты.
При выборе карты предпросмотр запрашивает .osu с проверкой SHA-256.
Последние шесть проверенных исходников хранятся в памяти вкладки.
При ограничении частоты запросов повтор учитывает Retry-After. Можно выбрать
локальный .osu и отдельно подключить свой аудиофайл. Для импорта нажмите «Добавить карту» и укажите
beatmap ID либо файл. Успешная загрузка открывает карточку. Для публикации файла
в каталоге нужна настройка пары OSU_LAB_OSU_CLIENT_ID и OSU_LAB_OSU_CLIENT_SECRET.
Без успешной проверки карточка доступна по ID анализа вне поиска. Авторизации
пока нет; сервис предназначен для локального использования.

## Фоновое пополнение

Сервис `sync` загружает [архив data.ppy.sh](https://data.ppy.sh/2026_12_01_osu_files.tar.bz2)
за 1 декабря 2026 года в RAM (1,49 ГБ плюс память процессов). Проверяет SHA-256
архива и обрабатывает файлы пакетами по 64. После остановки архив скачивается
заново, завершённые пакеты пропускаются. Для запуска без загрузки исключите
`sync` из команды. ID в файле остаётся заявленным до отдельной сверки checksum.

Сразу после архива и далее раз в сутки сервис сверяет ranked и approved
osu!standard через Hinamizawa с перекрытием в семь дней. Задания идут через
PostgreSQL и RabbitMQ. При 429/503 учитывается Retry-After. Отказ 401/403
виден в /lab, `GET /lab/api/sync` и логах. После восстановления доступа
оператор может снять паузу в PostgreSQL командой
`UPDATE catalogue_sync SET issue = NULL WHERE id = 1`.
Открытая вкладка проверяет обновления каждые 10 секунд.

Перед запуском CPU PostgreSQL проверяет SHA-256, версии алгоритма и парсера,
конфигурацию и готовность запрошенных результатов, включая текущую модель.
При смене версии перезапустите сервисы с новым образом. Сервис повторит
проход архива и сверку с даты снимка. Карты вне этих источников можно
загрузить повторно вручную. Исходники в БД не хранятся. Старые расчёты сохраняются.
[Сегменты](docs/architecture/catalogue-segments.md) остаются доступны через
прежний API, для поиска по прогнозам .NET не требуется.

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
