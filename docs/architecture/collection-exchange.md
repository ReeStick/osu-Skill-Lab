# Обмен подборками osu!

Status: implemented, legacy collection.db and desktop lazer import
Date: 2026-12-20

## Формат и целевой клиент

Подборки состоят из MD5 конкретных difficulty (.osu bytes). Источник
идентичности — уже рассчитанный `beatmap_inputs.source_md5`. File IDs,
названия и mapset membership не используются для сопоставления.

Для обмена реализован legacy `collection.db`. Формат описан в
[официальной wiki](https://github.com/ppy/osu/wiki/Legacy-database-file-structure).
Два little-endian Int32 (версия и число коллекций), затем имя, количество
MD5 и строки хешей для каждой коллекции. Строки имеют marker 0x0b, длину
UTF-8 в 7-bit encoding и байты. Reader также понимает пустой marker 0x00.
Export использует version 20150203. Импорт учитывает length/count bounds,
валидирует UTF-8/MD5, сохраняет порядок уникальных нормализованных MD5,
отклоняет повреждённые или неполные файлы.

Текущий desktop osu!lazer принимает legacy collection.db посредством
штатного импорта из stable. Для проверки выбран релиз 2026.1215.0-lazer
(`670af6679e8effa40d08fde85ab6344343d09f19`). Файлы `LegacyCollectionImporter`,
`LegacyImportManager` и `SerializationReader` побайтово совпадают с ревизией
пакета 2026.1204.0 (`95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc`).
Импорт объединяет MD5 с существующей коллекцией с точно таким же именем.
Неустановленные карты сохраняют membership по MD5 и станут доступными
при появлении подходящих байтов.
[Importer](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game/Database/LegacyCollectionImporter.cs),
[manager](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game/Database/LegacyImportManager.cs),
[upstream test](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game.Tests/Collections/IO/ImportCollectionsTest.cs).

Fumen также работает с MD5 и умеет сохранять legacy collection.db.
Выбранный формат совместим с этим способом обмена.
[Fumen collections, SHA 0fd0530aa5ba24ff642ff6ba524c583915cfe753](https://github.com/DerTesti/fumen/blob/0fd0530aa5ba24ff642ff6ba524c583915cfe753/src-tauri/src/collections.rs).
Fumen может прочитать коллекции из локального lazer и экспортировать их
в этот формат. Skill Lab работает с browser uploads и downloads.

## Сценарий `/lab`

Подборка находится в RAM вкладки. Можно добавлять выбранную карту или все
загруженные результаты текстового/сегментного поиска, удалять отдельные MD5,
импортировать collection.db и выбрать коллекцию из файла. Серверный lookup
показывает matched/missing/ambiguous. Неразрешённые валидные MD5 сохраняются
в подборке и экспортируются, чтобы можно было восстановить их после
получения точной редакции карты. Две различные версии с одним MD5 помечаются
ambiguous. Поиск ограничен текущим basic профилем каталога.

Export предлагает два варианта:

- `collection.db`: одна выбранная подборка. Для объединения с существующим
  stable-файлом использовать менеджер коллекций, поскольку файл представляет
  только текущую подборку.
- `skill-lab-collection.zip`: распаковать в папку. Корень содержит
  `collection.db` и пустой `osu!.import.cfg`, подходящий критерию распознавания
  legacy install. В desktop lazer открыть setup wizard, выбрать эту папку
  на шаге импорта, включить Collections и выполнить import. Файлы карт и
  аудио в ZIP отсутствуют, карты должны быть доступны в игре отдельно.

Для направления lazer → сайт можно использовать экспорт collection.db из
Fumen. Работа напрямую с `client.realm`, перезапись файлов клиента,
автоматическое получение отсутствующих карт и серверное сохранение
пользовательских коллекций в этот срез не входят.

## API и границы

- `POST /lab/api/collections/read` принимает raw collection.db до 2 MiB,
  выдаёт version и список коллекций. До 256 коллекций, 5000 MD5 в одной,
  суммарно до 20 000, имя до 1024 UTF-8 bytes. Полностью пустая legacy
  коллекция допустима при чтении.
- `POST /lab/api/collections/resolve` принимает `{"hashes": ["..."]}`
  (1–5000), возвращает `md5`, `status`, `row` при единственном совпадении.
  `LabRow.md5` содержит MD5 принятых байтов. Uppercase приводится к lowercase.
- `POST /lab/api/collections/export?target=lazer|stable` принимает `name` и
  `hashes` (1–5000), выдаёт binary attachment. Имя сохраняет исходные пробелы
  и Unicode; требуется непустое название без NUL. Файловые имена фиксированы.

Запросы выполняются с ограничениями в RAM; parser и ZIP выполняются вне
HTTP event loop. Коллекции не записываются ни в БД, ни в learning labels.
Lookup не запрашивает внешние сервисы, неизвестная редакция не заменяется
по claimed ID. Пользовательские названия и хеши используются только в
конкретном запросе и состоянии вкладки.

## Проверка совместимости

На публичном upstream fixture `Collections/collections.db` (473 bytes,
SHA-256 `732a74592445b0ca2af0edb29c99dd3742fdae19170b8f0bf978cc081c48233f`)
получены version 20200907, коллекции First (1 MD5) и Second (12 MD5).
Отдельный экспорт и чтение обеих коллекций совпали. Файл fixture в Git
проекта не добавляется.

`tests/unit/test_collection_file.py` использует отдельный `.NET 10` probe
с настоящим `LegacyImportManager`, `LegacyCollectionImporter` и свежим
Realm. Проверено распознавание экспортной папки, повторный импорт и
объединение Unicode-имени с тремя уникальными MD5 без установленных карт.
Это проверка импортера опубликованного клиента в изолированном storage.
