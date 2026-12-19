# 2026-12-19 — Переориентация анализа скиллсетов

## Цель и решение

Владелец согласовал глубокие скиллсеты с общей семантикой на основе публичных
обсуждений osu!, приоритет общего каталога и быстрый обмен коллекциями с игрой.
ADR-0012 фиксирует изменение приоритета. Массовую разметку и ML заморозили
как направление развития, сохранив существующий исследовательский workbench.
Roadmap, TASKS, AGENTS и критерии M3/M4 приведены в соответствие с решением.

## Реализация

Первый локальный детектор quarter-beat-circle-series/1 и CLI inspect-patterns.
Версионированный отчёт включает SHA-256, параметры, число серий и совпавшие
границы с scalar evidence. Условия применяются совместно к серии. Существующие
basic-raw, API, БД и UI не изменялись. Новых зависимостей нет.

Выбрана консервативная область применимости raw circle series без mods.
Детектор полезен для проверки потери порядка объектов и семантики совместного
поиска. Пороги и общеупотребительные названия скиллсетов предстоит проверить.
Подробнее: [контракт](../architecture/skill-analysis.md) и
[эксперимент](../experiments/2026-12-19-circle-series.md).

## Проверки и проблемы

- `.venv/Scripts/python.exe -m pytest tests/unit/test_patterns.py tests/unit/test_cli.py tests/unit/test_features.py -q`
  — 25 passed. Первый прогон выявил NameError из-за перенесённого assert
  в CLI-тесте; assert возвращён в исходный тест.
- `.venv/Scripts/python.exe -m ruff check src/osu_skill_lab/analysis/patterns.py src/osu_skill_lab/cli.py tests/unit/test_patterns.py tests/unit/test_cli.py`
  — успешно после исправления B008/F821.
- `.venv/Scripts/python.exe -m ruff format --check src/osu_skill_lab/analysis/patterns.py src/osu_skill_lab/cli.py tests/unit/test_patterns.py tests/unit/test_cli.py`
  — 4 files already formatted.
- `.venv/Scripts/python.exe -m mypy src/osu_skill_lab/analysis/patterns.py src/osu_skill_lab/cli.py tests/unit/test_patterns.py tests/unit/test_cli.py`
  — success, 4 source files.
- `.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-patterns data/unpacked_osu_maps --recursive --min-notes 16 --min-bpm 160 --max-bpm 240 --min-spacing-px 40`
  — exit 0, 33 карты, 1040 серий, 68 совпавших серий в 16 картах.
  Качество классификации не проверялось.
- PostgreSQL, broker, browser и Docker deployment не затронуты и не запускались.
  Образы и пользовательские данные не удалялись.

## Следующие шаги

Проверка точного upstream engine/binding и реализация provenance; effective
gameplay geometry, независимые примеры для spaced streams, затем typed storage
и поиск/таймлайн. До интеграции измерить coverage и ресурсную стоимость.
