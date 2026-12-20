# Версионированные участки в каталоге

Status: runtime slice, NoMod 1×
Date: 2026-12-20

API upload, mirror import и batch worker могут вычислить `catalogue-segments/1`
из готовых байтов в существующем CPU-процессе. Собранный .NET 8 reference
2025.1013.0 входит в Docker image. Для локального запуска установить
`OSU_LAB_SEGMENT_REFERENCE_DLL` в путь к [закреплённой сборке](../../tests/reference/README.md).
Отсутствие настройки в native runtime оставляет только прежние базовые
результаты. Новые batch jobs фиксируют `basic-difficulty-segments/1` и hash
всех параметров, когда провайдер настроен. Старые `basic-raw/1` и
`basic-and-difficulty/1` jobs сохраняют свою конфигурацию. При недоступной
версии worker завершает job с `pipeline_version_mismatch`.

## Профиль и хранение

Миграция 0009 создаёт snapshot, окна и отдельные candidate spans. Identity
включает SHA-256 входных байтов, parser version и configuration. Configuration
содержит engine package/upstream, версии gameplay/segment/visual/pattern,
правило и tolerance, query, mods/rate и лимиты. В snapshot хранится только
bounded config, status, время вычисления и coverage. Подчинённые таблицы
содержат типизированные числа, диапазоны и индексы объектов. Исходные байты,
геометрия отдельных объектов, массивы strains и пути слайдеров временны.

Окна начинаются с первого onset, длина 2000 мс, шаг 1000 мс. Последнее окно
может быть обрезано. Границы полуоткрытые во времени файла. Хранятся число
целей/кругов/слайдеров, общее число переходов, onset density, медиана
интервала, median/p90 head spacing, median tail spacing/gap, углы, occupied
time, сумма пути завершённых слайдеров, пики load и visual summary.
Смысл величин соответствует [local-segments](local-segments.md).
Фрагменты v2 хранятся со всеми исходными scalar evidence из PatternSpan.
Конец candidate span соответствует времени последней головы. Это
исследовательские кандидаты, валидность пользовательских тегов пока открыта.

Максимум 2048 окон и 4096 candidate spans на snapshot. При превышении,
ошибке reference или невозможности расчёта сохраняется `failed` с кодом и
без частичных строк. Ограничения visual pair/trace и offline query действуют
внутри вычисления. Поиск включает только `complete` текущего профиля.
Пустая карта может иметь complete snapshot с нулём строк. Повтор failed
snapshot может восстановиться; complete immutable. Запись всех rows,
basic/difficulty и source receipt проходит в одной транзакции. Повторный
import с теми же байтами дедуплицируется. Повторный расчёт старой карты
требует вновь предоставить её исходные байты. Downgrade 0009 блокируется
при наличии сохранённых snapshots.

## Поиск и timeline

- `GET /lab/api/segments/search` принимает `q`, `after_id`, `limit` (1–100),
  опциональный `candidate` и числовые фильтры `min_notes`, `min_rate`,
  `min_duration_ms`, `max_interval_ms`, `min_head_spacing_radii`,
  `min_tail_spacing_radii`. Без candidate ищет в измеряемых окнах.
  `min_visible_heads`, `min_movement_mass` относятся только к окнам.
  `min_rate` у окон означает onset density, у candidate — transitions/s.
  Все условия SQL применяет к одной строке; null не проходит числовой фильтр.
  Возвращается самый ранний подходящий участок каждой difficulty (с tie-break
  по ordinal), identity и map metadata, cursor и число покрытых/всех карт
  текущего basic профиля с учётом text search. Counts наблюдаются во время запроса.
- `GET /lab/api/analyses/{id}/segments` возвращает bounded snapshot текущего
  профиля или null. Параметр `identity_sha256` позволяет явно прочитать
  сохранённую версию того же input/parser. Сводки версий также доступны
  в `GET /analyses/{id}`. Failed snapshot возвращает ошибку без rows.
- `/lab` поддерживает обычный текстовый каталог и отдельные фильтры поиска
  участков. В карточке показаны график плотности, кандидаты и список
  таймкодов. Выбор из результатов или timeline перематывает browser preview
  после проверки SHA-256 локального файла. При отсутствии файла выбор
  сохраняется до его прикрепления. Сырые исходники остаются transient.

В текущем продукте сохраняется NM-профиль. Другие playback contexts,
текущий .NET 10 Reading engine, дополнительные локальные распределения и
автоматические tag assignments требуют версионированных последующих срезов.
