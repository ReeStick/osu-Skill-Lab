# Передача контекста osu! Skill Lab

Актуально на 20 декабря 2026 года. Открыт M3. Предыдущий снимок о доработке
интерфейса доступен через `git show 4043a43:HANDOFF.md`. Состояние локальных
сервисов, БД и ветки проверять заново.

## Что согласовано с владельцем

- Анализировать требования конкретной difficulty osu!standard. Опираться на
  открытые разработки и обсуждения osu! difficulty и на употребление терминов
  разными игроками. Цель — понятный новичку поиск по общему каталогу.
- Давать объяснение с переходом к конкретному участку. Условия одного запроса
  должны выполняться вместе в этом участке.
- Коллекции нужны для быстрого импорта и экспорта выбранных на сайте карт.
  Предпочтения одного игрока не задают смысл общего скиллсета.
- Ориентир для организации библиотеки и просмотра — Fumen и osu!lazer.
  Платформа проекта — веб. Обмен реализован через legacy collection.db и
  импортируемый desktop lazer ZIP, совместимость проверена official importer.

## Что работает

| Вход | Результат |
| --- | --- |
| Upload, import, worker | `basic-raw/1`, NoMod difficulty snapshot rosu-pp 2025 и `catalogue-segments/1` при настроенном reference (в Docker включён) |
| `/lab` | Каталог, поиск участков, timeline/seek, сбор и обмен подборками, ручные теги и checksum-verified preview |
| `/lab/research` | Правила и экспериментальная логистическая модель по ручной разметке |
| `inspect-intervals` | Локальные серии кругов по фактическим интервалам в файле |
| `inspect-patterns` | Воспроизведение эксперимента с интервалом в ¼ длительности доли |
| `inspect-geometry` | Offline измерение регулярных circle runs по effective позициям official NuGet 2025.1013.0 |
| `inspect-circle-windows` | Offline кандидаты в джампы, стримы и spaced streams по локальным окнам. Границы, расстояния, углы и покрытие |
| `inspect-gameplay` | Offline фактические отношения интервалов, знаковые повороты, head/exit geometry, slider traversal, upstream movement |
| `inspect-segments` | Offline локальные агрегаты по временному диапазону/окнам, занятость, промежутки, визуальный контекст по `--include-visual` |
| `inspect-visual` | Offline scheduled head visibility, overlap голов, путей и хвостов слайдеров с таймкодами |
| `inspect-official` | Explicit .NET 10 reference 2026.1204.0: Reading и strains, score-dependent lazer PP; `--store` сохраняет новые scalar snapshots |
| `inspect-pattern-candidates` | Offline исследование v2: jump, linear_jump, stream/spaced_stream, bursts, cutstream, slider_jump с локальным контекстом |

Измерения сегментов доступны через CLI и отдельный runtime профиль. API возвращает `difficulty_snapshots`
с версиями, SR/aim/speed/flashlight и статусом. Миграция 0008 поддерживает
дополнительно Reading и отдельные PP snapshots при явном сохранении через CLI.
Gameplay/segment/visual v2 поддерживают EZ/HR/HD/DT/HT и постоянный clock rate.
Миграция 0009 хранит scalar windows и отдельные candidate spans. Search
проверяет условия на одном участке, timeline перематывает проверенный .osu.
Подборки MD5 собираются в RAM вкладки, экспорт и импорт через явный API.
Автоматический запуск engine 2026 в runtime, выдача PP в UI и проверенные
автоматические теги остаются в плане.

## Как продолжать

1. Сверить [AGENTS](AGENTS.md), [текущие задачи](TASKS.md), [план](ROADMAP.md),
   `git status`, последние коммиты и [журнал](docs/devlog/README.md).
2. Прочитать [контракт анализа](docs/architecture/skill-analysis.md) и
   [ADR-0012](docs/adr/0012-evidence-based-skill-analysis.md). Доля бита,
   BPM и длина серии по отдельности не определяют stream или jump.
3. Первый срез M3.1 реализован. Прочитать [runtime contract](docs/architecture/difficulty-runtime.md)
   и [сопоставление engine](docs/experiments/2026-12-19-difficulty-provider.md).
   [Current official engine](docs/architecture/current-engine.md) добавляет
   Reading, aim/speed/reading object strains и PP для заданных lazer score
   scenarios. Версии пакета, клиента и серверного расчёта osu! различаются.
   Применение миграции и сосуществование старых и новых результатов проверены
   в изолированном PostgreSQL. Следующая интеграция engine требует работы с runtime.
4. Effective geometry и первый исследовательский поиск реализованы.
   [Эксперимент](docs/experiments/2026-12-19-spaced-stream-research.md)
   выявил пропуски строгого spacing-фильтра. [Исследование окон](docs/experiments/2026-12-19-circle-windows.md)
   воспроизвело смешение с джампами на 260 BPM. [Новые измерения](docs/architecture/gameplay-measurements.md)
   охватывают локальный ритм, порядок углов и слайдеры.
   [Сегменты и визуальный контекст](docs/architecture/local-segments.md)
   реализованы с mods/rate, scheduled slider trace/tail context и decayed
   состоянием нагрузки. [Исследование v2](docs/experiments/2026-12-20-pattern-v2.md)
   проверило новые группы и три независимых указания на время. Выявлены пропуски
   линейных джампов с разворотами, граничной частоты и более сложных cutstreams.
   Отношения ритмов (например 1,5 и 2) остаются измерениями для исследования.
   Собранные указания на уровне карты не доказывают локальную классификацию.
   Массовое обучение и сбор ручных меток отложены.
5. Текущий список TASKS закрыт. Прочитать [catalogue segments](docs/architecture/catalogue-segments.md)
   и [collection exchange](docs/architecture/collection-exchange.md). Сбор
   подборок из результатов поиска и обмен MD5 проверены. Для старых карт
   повторный анализ требует исходных байтов. В native runtime указать
   `OSU_LAB_SEGMENT_REFERENCE_DLL`; Docker image включает reference.
   Дальнейший объём сверять с владельцем и ROADMAP. Открытые критерии M3/M4
   включают проверку качества tag definitions, runtime planner, расширение
   измерений и official 2026 runtime integration.

Для исполнения пунктов 3 и 4 использовать [пошаговую инструкцию M3](docs/milestones/003-engine-and-patterns.md).
