# Каталог и объяснение тегов

Runtime NoMod v14. `catalogue-segments/4`, `gameplay-pattern-candidates/6`,
`map-skill-coverage/1`. Метрики и правила имеют полную configuration identity.
Пересчёт файла создаёт новый snapshot, предыдущие результаты сохраняются.
Переиспользуется CPU worker и закреплённая effective geometry reference.

## Паттерны и покрытие

Паттерн содержит ≥5 смежных кругов/голов слайдеров (четыре перехода).
Переходы с участием спиннера не дают паттерн. Для каждой разновидности
объединяются пересекающиеся диапазоны индексов. Числитель — количество
уникальных нот в объединении, знаменатель — head_object_count всей карты.
В Jumps объединяются jump, linear_jump, slider_jump. В Streams — stream,
spaced_stream, cutstream. В Bursts — burst, spaced_burst.
Доля ≥0.20 даёт тег семейства или подтипа, разные навыки оцениваются
независимо. Ранжирование по выбранному навыку — процент покрытия, затем ID.
Порог — экспериментальная эвристика, не вероятность. Отчёт о качестве
в [skill-audit](../experiments/skill-audit.md).

Владелец согласовал будущую политику выбора главных тегов (минимум 10%,
разница с лидером своей группы ≤10 п.п.) и расширение на 14 направлений.
Она описана в [спецификации навыков](skill-taxonomy.md), внедрение
запланировано в [TASKS](../../TASKS.md). Текущий runtime использует
описанную выше политику 20%.

В таблице map_skill_coverage (0011) сохраняются scalar count, coverage,
sections, longest_notes; требуемые таймкоды остаются в segment_candidates.
В старых map_skills (0010) покрытие оценивалось по переходам и без порога.
Прежние snapshots остаются читаемыми. Закреплённые batch jobs с
недоступной версией завершаются pipeline_version_mismatch.

## API и UI

- GET /lab/api/catalogue — q, min/max_sr, min/max_ar, min/max_od,
  skill (семейство или подтип), limit, cursor. Сверенные checksum и
  полученные через mirror inputs. Указанный skill требует актуального тега.
- GET /lab/api/analyses/{id} — AnalysisRecord, current_identity, versions.
  Версия содержит конфигурацию, status, полный список ненулевых покрытий
  и legacy_coverage для старого ранжирования.
- GET /lab/api/analyses/{id}/segments?identity_sha256=... — точные
  scalar windows и локальные candidate spans этой версии.
- GET /lab/api/analyses/{id}/preview — загрузка exact SHA-256 через
  существующий mirror adapter. Несовпадение редакции и недоступный источник
  сообщаются явно, возможно прикрепить локальный файл.
- POST /analyses raw .osu, POST /imports/hinamizawa/{id}, POST
  /analyses/{id}/verify-osu — используются для добавления и сверки.

Каталог скрывает неподтверждённые upload-only inputs. При локальной
эксплуатации без auth ссылки на анализы доступны напрямую.
Плеер приблизительный, исходник и аудио в RAM браузера. Все теги
вычисляются автоматически, пользователь не редактирует назначения.
