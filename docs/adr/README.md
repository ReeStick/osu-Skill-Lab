# Architecture Decision Records

Значимые решения фиксируются отдельно, мелкие изменения — в devlog.
Принятое решение не переписывается задним числом: новое ADR ссылается на прежнее,
а статус прежнего меняется на Superseded.

- [0001 — Модульный монолит](0001-modular-monolith.md).
- [0002 — PostgreSQL и async persistence](0002-postgresql-async.md).
- [0003 — Временные входы и компактные результаты](0003-transient-inputs-compact-results.md).
- [0004 — Версии вычислителей и семейства метрик](0004-versioned-metric-families.md).
- [0005 — Явная сверка и metadata osu! API](0005-osu-checksum-metadata.md).
- [0006 — Пакетный импорт и зеркала](0006-mirror-batch-import.md), заменяет пункт 6 ADR-0005.
- [0007 — Долговечные jobs, доставка и временный input](0007-durable-batch-delivery.md).
- [0008 — Расширяемые теги и compute budget M3](0008-extensible-tags-and-compute-budget.md).
- [0009 — Общая runtime queue и мощность worker](0009-worker-concurrency.md),
  заменяет ограничение worker capacity в пункте 6 ADR-0007.
- [0010 — Гибридный интерфейс разметки и baseline](0010-hybrid-label-workbench.md).
- [0011 — Карта и разметка](0011-map-first-workbench.md).
- [0012 — Анализ скиллсетов по измеряемым паттернам](0012-evidence-based-skill-analysis.md),
  уточняет направление ADR-0004/0008/0010/0011.

## Шаблон

```markdown
# ADR-NNNN: Название
Status: Proposed | Accepted | Superseded
Date: YYYY-MM-DD

## Context
## Decision
## Alternatives
## Consequences
## Revisit conditions
```
