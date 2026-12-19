# 2026-12-20 — Измерения ритма, поворотов и слайдеров

Владелец уточнил приоритет. Пока расширять основные измерения, включая
соотношения ритмов, затем вернуться к разделению джампов и стримов и связи
с актуальной PP. Срез реализует `inspect-gameplay`, контракт
`gameplay-transitions/1` и расширенный ответ pinned .NET reference
`official-gameplay/1`. Для последнего добавлен opt-in аргумент
`--gameplay` и вызов upstream CreateDifficultyHitObjects через подкласс.
Существующий offline pattern baseline сохраняет свои критерии.
Переиспользованы проверка соответствия объектов и расчёт угла поворота.

Описаны различия onset interval, tail gap, head/tail spacing, signed turn,
path traversal и upstream lazy movement, особый случай первого слайдера.
Добавлены распределения с count, min, p10, median, p90, max, счётчики
типов переходов, перекрытий и неприменимых измерений. Режим
`--summary-only` уменьшает объём вывода. Данные в сервис и БД пока не пишутся.
[Контракт](../architecture/gameplay-measurements.md).

## Выполненные проверки

- `dotnet build tests/reference/OsuReference.csproj --nologo -v quiet -p:RestoreLockedMode=true -p:BaseOutputPath="$PWD/.tools/difficulty-reference/reference-bin/" -p:BaseIntermediateOutputPath="$PWD/.tools/difficulty-reference/reference-obj/"`.
  Успешная сборка, 0 ошибок и предупреждений.
- `OSU_REFERENCE_DLL` установлен на собранный DLL.
  `.venv/Scripts/python.exe -m pytest -q tests/unit/test_gameplay.py tests/unit/test_geometry.py tests/unit/test_circle_windows.py tests/unit/test_difficulty.py tests/unit/test_patterns.py tests/unit/test_cli.py`.
  51 passed. Включено сравнение исторических difficulty scalars, реальные
  SV/repeat cases, overlapping targets, первый слайдер, спиннеры,
  относительные интервалы и зеркальная геометрия.
- `.venv/Scripts/ruff.exe check .`, `.venv/Scripts/ruff.exe format --check .`
  и `.venv/Scripts/python.exe -m mypy` прошли. 176 файлов отформатированы,
  mypy проверил 104 source files.
- `inspect-gameplay data/unpacked_osu_maps --recursive --reference-dll $dll --summary-only`
  обработал 33/33 файлов, 26367 переходов и 9690 слайдеров.
  `probe_public_examples.py` с `--gameplay` и ранее закреплённым manifest
  обработал 10/10 публичных карт. Числа покрытия, примеры и команды
  воспроизведения приведены в [отчёте](../experiments/2026-12-20-gameplay-measurements.md).
- Зависимости и lock-файлы не менялись. Docker-образы не собирались и
  не удалялись. Серверный runtime и PostgreSQL не входили в этот offline срез.

Далее локальные агрегаты и контекст нагрузки. Результаты current PP и
reading требуют отдельного engine-среза. Версии существующих difficulty
snapshots сохраняют прежний смысл.
