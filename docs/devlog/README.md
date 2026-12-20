# Development log

Журнал содержит реальные решения, проверки и неудачи. Не подменяет CHANGELOG.
После существенного этапа создайте `YYYY-MM-DD-topic.md`; используйте дату
владельца проекта, а не произвольную дату хоста. Ссылки на коммиты добавляйте
только после их появления. Запланированное явно отделяйте от выполненного.

- [2026-10-25 — Project Foundation](2026-10-25-project-foundation.md).
- [2026-10-25 — Локальная распаковка .osz](2026-10-25-local-osz-extraction.md).
- [2026-10-25 — Аналитический reader .osu](2026-10-25-analytical-osu-reader.md).
- [2026-10-25 — Компактное хранение и REST-анализ](2026-10-25-compact-analysis-pipeline.md).
- [2026-10-25 — Эволюция метрик и подготовка osu! API](2026-10-25-metric-evolution-plan.md).
- [2026-10-25 — OAuth и сверка checksum с osu! API](2026-10-25-osu-api-verification.md).
- [2026-10-25 — План batch import через зеркала](2026-10-25-mirror-batch-plan.md).
- [2026-10-25 — Адаптер Hinamizawa и import provenance](2026-10-25-hinamizawa-import.md).
- [2026-10-26 — Долговечные batch jobs и RabbitMQ worker](2026-10-26-durable-batch-processing.md).
- [2026-10-26 — Архитектура тегов и compute budget M3](2026-10-26-tag-pipeline-design.md).
- [2026-10-26 — Runtime queue и worker capacity](2026-10-26-runtime-worker-concurrency.md).
- [2026-10-26 — Гибридный workbench разметки](2026-10-26-label-workbench.md).
- [2026-10-26 — Передача контекста в новый чат](2026-10-26-chat-handoff.md).
- [2026-10-26 — Доработка UI](2026-10-26-ui-feedback.md).
- [2026-11-01 — Просмотр карты и разметка](2026-11-01-map-first-workbench.md).
- [2026-12-19 — Переориентация анализа скиллсетов](2026-12-19-skill-analysis-direction.md).
- [2026-12-19 — Проверка контекста и интервалов](2026-12-19-timing-audit.md).
- [2026-12-19 — Difficulty snapshots и effective geometry](2026-12-19-difficulty-and-geometry.md).
- [2026-12-19 — Локальные окна, джампы на 260 BPM и сверка с голосами](2026-12-19-circle-windows.md).
- [2026-12-20 — Игровые переходы, относительный ритм и слайдеры](2026-12-20-gameplay-measurements.md).
- [2026-12-20 — Локальные сегменты, занятость времени и видимость голов](2026-12-20-local-segments.md).
- [2026-12-20 — Mods, clock rate, следы слайдеров и состояние нагрузки](2026-12-20-playback-context.md).
- [2026-12-20 — Current official engine, strains, score PP](2026-12-20-current-engine.md).
- [2026-12-20 — Pattern v2 и независимые фрагменты](2026-12-20-pattern-v2.md).
- [2026-12-20 — Сегменты в каталоге и timeline](2026-12-20-catalogue-segments.md).
- [2026-12-20 — Обмен коллекциями и финальная проверка текущего TASKS](2026-12-20-collection-exchange.md).

## Шаблон

```markdown
# YYYY-MM-DD — Тема
## Цель
## Исходная проблема
## Рассмотренные решения
## Принятое решение
## Реализация
## Проблемы
## Проверки
## Что я узнал
## Что можно улучшить
## Следующие шаги
```

Записывайте точные команды, итог, ограничения проверки и связь с кодом/ADR.
Не включайте секреты, персональные данные и придуманные истории успеха.
