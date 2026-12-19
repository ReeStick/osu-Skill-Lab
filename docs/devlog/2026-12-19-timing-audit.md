# 2026-12-19 — Проверка контекста и интервалов

После ревизии `4043a43` обнаружены устаревшие указания о приоритете UI
в HANDOFF и TASKS. В документах уточнены текущий M3, роль коллекций,
исследовательский статус spaced streams и границы действующего CLI.
Старый снимок HANDOFF доступен в Git.

Фильтр `inspect-patterns` измерял соответствие длительности 1/4 доли
с допуском и не назначал теги. На одних и тех же кругах при 100 и 200 BPM
он дал разное число серий. Сохранили его для воспроизведения. Добавили
`inspect-intervals` с независимым от красных точек измерением для кругов.
Допуск и минимальная длина — исследовательские параметры.

## Проверки

В PowerShell из корня проекта выполнены команды

```powershell
$files = @('src/osu_skill_lab/analysis/patterns.py','src/osu_skill_lab/cli.py','tests/unit/test_patterns.py','tests/unit/test_cli.py')
.venv/Scripts/python.exe -m ruff format --check @files
.venv/Scripts/python.exe -m ruff check @files
.venv/Scripts/python.exe -m mypy @files
.venv/Scripts/python.exe -m pytest tests/unit/test_patterns.py tests/unit/test_cli.py tests/unit/test_features.py -q
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-intervals data/unpacked_osu_maps --recursive
```

Формат, Ruff и mypy прошли для четырёх файлов, 32 теста прошли.
CLI завершился с кодом 0. [Результаты и ограничения](../experiments/2026-12-19-circle-series.md)
зафиксированы для 33 локальных файлов. Изменения касаются CLI и документации.
Сборка Docker и удаление образов не проводились.
