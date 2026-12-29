# Реализованный difficulty provider

Автоматический runtime использует rosu-pp 4.0.1 (binding 4.0.2),
отдельный [official calculator 2026](current-engine.md) доступен через CLI.
Поддерживаются osu!standard v14, NoMod, скорость 1× и lazer semantics
конкретного закреплённого порта. Версии и сравнение с официальным
вычислителем приведены в историческом отчёте (Git 061cb07).

## Расчёт и хранение

Upload и импорт передают исходные байты в существующий CPU-процесс.
В `prepare_analysis(data, include_difficulty=True)` выполняются выборочный
reader, `basic-raw/1` и затем адаптер native difficulty. В сервис возвращается
компактный результат с параметрами расчёта. Хранилище получает тот же
`beatmap_inputs.id`, базовый результат и отдельный `difficulty_snapshots`
(миграция `0007_difficulty`). Транзакция остаётся общей.

Identity включает SHA-256 исходника, parser revision, объект
`DifficultyConfiguration` (версии binding, Rust engine, upstream, decoder,
adapter и schema, mode/mods/rate/compatibility). Канонический JSON с
сортировкой ключей и компактными разделителями хешируется SHA-256.
Смена конфигурации создаёт новый snapshot. Batch закрепляет identity pipeline
с базовой, difficulty и segment конфигурацией. Текущий режим
`basic-difficulty-segments/10`; совместимость исторических профилей задаёт
`application/preparation.py`. Неизвестная identity даёт
`pipeline_version_mismatch`. Повтор upload после изменения engine
может добавить новый snapshot к прежнему ID анализа и вернуть 201.

API `POST /analyses`, `GET /analyses/{id}` и списки возвращают
`difficulty_snapshots` в порядке ID записи. Исторический input без
расчёта получает пустой список. Каждый элемент содержит
`identity_sha256`, `parser_version`, `configuration`, `status`, `error_code`,
`elapsed_ms`, `computed_at` и `values`. Complete включает SR, aim, speed,
flashlight, slider_factor и max_combo. `reading_supported=false` фиксирует
отсутствие Reading у этого порта для standard. Flashlight равен 0 при NoMod
в этой ревизии. [Score-dependent PP](current-engine.md) хранится отдельно.

| Статус | Семантика |
| --- | --- |
| complete | Измерения сохранены; повтор той же identity сохраняет исходную запись |
| unsupported | Вход или сценарий вне поддерживаемой области; values=null |
| failed | Ошибка адаптера, версии или native результата; values=null |

Failed может быть заменён первым завершившимся complete/unsupported при
повторной обработке. Успешные измерения остаются неизменными. Базовый анализ
может завершиться при unavailable difficulty; batch success относится к
получению анализа, конкретное состояние difficulty читается из snapshot.
Mirror cache различает базовый и расширенный профили и допускает повтор
после failed. Тело исключения нативной библиотеки наружу не выдаётся.

## Ограничения native входа

Кроме лимитов selective parser проверяется версия binding, SHA и числа
объектов каждого типа после native decode. Пропущенные reader поля
TimingPoints обязаны быть корректными 32-bit целыми для этой интеграции.
Native suspicion check запускается перед difficulty. Первый ресурсный
envelope ограничивает время объекта/timing в пределах ±24h, абсолютные
координаты до 8192, slider multiplier 0,1–10, tick rate 0,1–16,
red beat 1–60000 мс, длину слайдера 65536 px, spans 64 и суммарную
верхнюю оценку числа тиков в 200000. Это параметры защиты CPU/памяти
адаптера, с отказом `engine_resource_envelope`. Они входят в версию adapter.
Пустые карты пропускаются с `engine_empty_map`: порт выдаёт NaN aim/speed.
Другие невалидные численные выходы превращаются в failed.
