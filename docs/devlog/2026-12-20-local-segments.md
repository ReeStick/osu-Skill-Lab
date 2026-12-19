# 2026-12-20 — Локальные сегменты и visual head context

Владелец уточнил контекст условных обозначений делений доли и предложил
продолжать основные этапы. Соотношения 2:1 и 3:2 сохранены как направление
исследования. Развиты измерения в двух взаимосвязанных срезах.

`inspect-segments` использует общую агрегацию gameplay, полуоткрытые
границы, настраиваемые размер/шаг окна, локальные отношения к медиане
интервала, onset density, занятость, свободные промежутки и complete slider
coverage. Проверены пустые окна, последняя голова, carry-in и overlapping
objects. При неполном прохождении предыдущего слайдера маскируются
tail/engine minimum jump агрегаты. `inspect-visual` получает effective
preempt/fade, считает количество видимых голов и площадь парных
пересечений идеальных дисков. Для `inspect-segments --include-visual`
оба вида признаков используют один reference-вызов и общие временные области.
[Контракт](../architecture/local-segments.md).

## Выполненные проверки

- `dotnet build tests/reference/OsuReference.csproj --nologo -v quiet -p:RestoreLockedMode=true -p:BaseOutputPath="$PWD/.tools/difficulty-reference/reference-bin/" -p:BaseIntermediateOutputPath="$PWD/.tools/difficulty-reference/reference-obj/"`.
  Успешная сборка, 0 ошибок и предупреждений.
- `OSU_REFERENCE_DLL` установлен на собранный DLL.
  `.venv/Scripts/python.exe -m pytest -q tests/unit/test_visual_context.py tests/unit/test_gameplay_segments.py tests/unit/test_gameplay.py tests/unit/test_geometry.py tests/unit/test_circle_windows.py tests/unit/test_difficulty.py tests/unit/test_patterns.py tests/unit/test_cli.py`.
  64 passed. Сверены границы, отсутствие внешнего контекста отношений,
  относительные интервалы, занятость объединения, AR, stacking, area overlap,
  visual pair budget и равенство standalone/combined visual summaries.
- `.venv/Scripts/ruff.exe check .`, `.venv/Scripts/ruff.exe format --check .`
  и `.venv/Scripts/python.exe -m mypy` прошли. Первый Ruff выявил
  порядок импортов в reference adapter, исправлено. Финальная проверка
  184 файлов форматирования и 109 source files mypy.
- `inspect-segments data/unpacked_osu_maps --recursive --reference-dll $dll --window-ms 2000 --include-visual`:
  обработаны 33/33 карты, 2818 окон, 26400 голов объектов (включая
  спиннеры), 26344 визуальных anchors. Суммы количеств объектов,
  target anchors и границы занятости проверены для всего корпуса.
- `probe_public_examples.py` с `--segments`, ранее закреплённым manifest
  и DLL обработал 10/10 публичных карт. Сводные числа и три примера
  на одинаковом временном масштабе приведены в
  [отчёте](../experiments/2026-12-20-local-segments.md).
- Зависимости и lock-файлы не менялись. Docker-образы не собирались и
  не удалялись. Серверный runtime и PostgreSQL не входили в этот offline срез.

Далее проверка mods/rate и расширение visual coverage, затем актуальный
engine, отдельный PP и versioned storage. Поиск по участкам и теги
остаётся открытым направлением M3–M4.
