# 2026-12-20 — Mods, clock rate, слайдерные следы и локальное состояние

Первый из трёх последовательных пунктов TASKS. Реализованы
`PlaybackContext`, gameplay/segments/visual v2, опции `--mods`
(EZ, HD, HR, DT, HT) и `--clock-rate`. Скорость и модификации geometry
обрабатывает закреплённый official reference 2025.1013.0. Таймкоды границ
остаются в системе файла, интервалы, длительности и скорости пересчитаны
в игровое время. Поддерживаются постоянные скорости 0,50–2,00, с точностью
0,01 и совместимыми скоростными модами. Остальные моды пока ожидают отдельной
проверки. Для HD голов использована модель OpacityAt upstream.

Расширили визуальные данные официальной полилинией слайдера и его
effective tail. Для scheduled slider traces считаются потенциальные
геометрические пересечения при активном/предстоящем слайдере, расстояние
до пути и наложение хвостов. Это full-path геометрия, renderer, snake-in/out
и анимации имеют отдельный контекст. Состояние нагрузки представлено
двумя decayed impulses: начала кругов/слайдеров и tail spacing при
положительном gap. В каждом окне есть состояние перед началом и концом,
пики; half-life в игровых мс настраивается. Это измерительный proxy с
заданным decay, без порога fatigue или skill class.

## Проверки

- .NET build с locked restore, 0 ошибок/предупреждений после исправления
  namespace ModUtils.
- `ruff check .`, mypy (111 файлов) прошли. Целевой pytest
  `tests/unit/test_playback.py tests/unit/test_gameplay.py tests/unit/test_gameplay_segments.py tests/unit/test_visual_context.py tests/unit/test_geometry.py tests/unit/test_circle_windows.py tests/unit/test_difficulty.py tests/unit/test_cli.py`
  с `OSU_REFERENCE_DLL`: 57 passed. Первоначальная проверка точного
  отражения HR выявила влияние stacking и CS; для изолированной проверки
  отражения fixture отключает stacking. Проверены rate 1,35/0,75,
  HR/EZ размеры и отражение, HD fade, slider trace и перенос decay state.
- `inspect-segments data/unpacked_osu_maps --recursive --reference-dll $dll --window-ms 2000 --include-visual --mods <mods>`:
  NM, HR,DT, EZ,HT, HD по 33/33 карты и 2818 окон. Проверено покрытие
  всех голов, visual anchors и верхняя граница occupancy в игровых мс.
  Проверки полилиний: соответственно 403189, 330023, 993561, 403189.
  Wall time 13,62 / 13,73 / 13,89 / 13,79 с.

Обновления offline, без Docker rebuild и перезаписи snapshots.
