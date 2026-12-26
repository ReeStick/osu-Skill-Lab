# Effective geometry и локальный контекст

`analysis/gameplay.py`, `gameplay_segments.py`, `visual_context.py`;
`infrastructure/reference_geometry.py`. NuGet ppy.osu.Game.Rulesets.Osu
2025.1013.0, upstream 28c846b4d9366484792e27f4729cd1afa2cdeb66.
Версии gameplay-transitions/2, gameplay-segments/2, visual-head-context/2;
reference schemas official-gameplay/2 и official-visual/2.
Reference строит official playable beatmap, проверяются SHA-256, parser,
schema/package/upstream, типы/порядок объектов, mods/rate. Raw geometry
reader и effective gameplay разделены. v2 поддерживает совместимые
EZ/HR/HD/DT/HT и clock rate с точностью .01, каталог использует NoMod 1×.
Indices/start/end — file time, интервалы, duration, preempt/gap/time load —
игровые мс (деление на rate).

## Transition и traversal

| Поле | Смысл |
| --- | --- |
| target_index | Индекс следующего объекта (первый переход → 1) |
| onset_interval_ms | Разность начал целей |
| interval_ratio_to_previous | Отношение двух положительных onset intervals |
| tail_gap_ms | Onset цели минус effective end предыдущего (отрицательный = overlap) |
| head_spacing_radii | Effective stacked head/head distance / target radius |
| tail_spacing_radii | Effective previous end/head distance / target radius |
| tail_velocity_radii_per_second | Tail spacing / positive tail gap в секундах |
| circle_spacing_ratio_to_previous | Отношение соседних spacing в тройке circles с положительными интервалами |
| signed_circle_turn_deg | atan2(cross,dot), 0° прямо, +180° точный разворот, положительный знак clockwise |

Spinner и неположительный dt разрывают контекст отношения/углов. Spinner
имеет time признаки, координатные признаки отсутствуют. Нулевой знаменатель
или вектор → null; нулевой текущий шаг при положительном предыдущем → 0.
Скорость geometric spacing не моделирует реальную траекторию курсора.

`SliderTraversal`: official stacked end, span count, span duration,
Slider.Path.Distance / slider radius, полный body distance (× spans),
speed при положительной duration. Чётное число spans возвращает к head.
SV влияет на время, repeats на полную длину и end. Body travel и lazy cursor
travel различны.

`EngineMovement` из protected CreateDifficultyHitObjects:
adjusted_delta_time_ms (floor 25 ms), lazy/minimum_jump_distance_r50,
minimum_jump_time_ms, angle_rad (π прямо, 0 разворот), lazy_travel_distance_r50,
lazy_travel_time_ms, travel_distance_r50, travel_time_ms. r50/50 = радиусы.
Первый объект без difficulty hit object; первый исходящий слайдер имеет
geometry, lazy context может отсутствовать, engine использует head.
Engine minimum jump time и tail gap не совпадают по смыслу.
[Movement](https://github.com/ppy/osu/blob/28c846b4d9366484792e27f4729cd1afa2cdeb66/osu.Game.Rulesets.Osu/Difficulty/Preprocessing/OsuDifficultyHitObject.cs).

Распределения count/min/p10/median/p90/max, quantiles inclusive. При
count=1 все квантили равны, count=0 — null. Отчёт включает неположительные
интервалы/overlap, типы переходов, provenance.

## Окна и нагрузка

`gameplay_segments` uses half-open [start_ms,end_ms) file-time; default
первый onset…floor(max(effective_end_ms))+1, empty map — no windows.
Window/step ≥1 ms, ≤10 000 offline windows; last clipped и partial_window.
Окна без голов сохраняются; duration_gameplay_ms учитывает rate.
Переход включён, если обе головы внутри. Первый переход не наследует
ratio/angle снаружи. Если предыдущий slider заканчивается за окном,
tail spacing/gap/velocity/minimum jump не включаются в локальные
распределения, onset/head spacing и overlap count остаются.
Traversal целиком включается при start inside/end≤right boundary.
Reference engine measurements всё равно рассчитаны на полной карте.

- target_onsets_per_second = heads / duration (s); intervals_relative_to_median
  = positive dt / local median; sums head/tail normalized distances и
  complete_slider_distance_sum_radii.
- slider_occupied_ms, spinner_occupied_ms и occupied_ms — объединения
  интервалов с обрезкой по окну, включая объекты, начатые раньше.
  object_free_gaps_ms — положительные промежутки между ними и point heads,
  включая края окна. Перекрытия считаются один раз в occupied_ms.
- Load state: импульсы 1 на onset головы и tail spacing при positive gap;
  decay 2^(-elapsed/half-life), default 1000 gameplay ms. Учитывается вся
  предыдущая карта. State перед границей исключает events точно на ней;
  peak включает state на входе и события внутри окна. Это оценка нагрузки
  по расписанию, не физический отдых игрока.

## Визуальный контекст

`HeadContext` из effective TimePreempt/TimeFadeIn, stack height, positions,
radius. Момент наблюдения = scheduled onset. Другие головы с onset ≥ момента
и положительной opacity; simultaneous симметрично. NoMod opacity =
clamp((t-(onset-preempt))/fade_in,0,1) при t≤onset, HD upstream fade-out.
Visible future heads могут лежать за границей окна. Поля visible/fully_visible
other heads, opacity sum, simultaneous, overlap/coincident counts,
overlapping_opacity_sum, maximum_individual_overlap_fraction (max pair area
/ disk area, касание 0), nearest_visible_spacing_radii (target disk radius),
nearest_overlapping_onset_delta_ms, effective stack/preempt/fade.
Нет соседей: counts/area=0, nearest=null. v2 дополнительно пересечение диска
с full slider trace (official GetPathToProgress) и effective tail disk
в scheduled области preempt…slider end, active trace count. HD trace остаётся
номинальным полным путём. Skin/render effects, replay и настоящий reading
отдельны. До 5 млн pair checks; превышение — ошибка, не частичный отчёт.
[OpacityAt](https://github.com/ppy/osu/blob/28c846b4d9366484792e27f4729cd1afa2cdeb66/osu.Game.Rulesets.Osu/Difficulty/Preprocessing/OsuDifficultyHitObject.cs).

```powershell
uv run --locked osu-skill-lab inspect-gameplay example.osu --reference-dll $dll --summary-only
uv run --locked osu-skill-lab inspect-segments example.osu --reference-dll $dll --window-ms 2000 --include-visual
uv run --locked osu-skill-lab inspect-segments example.osu --reference-dll $dll --range-ms 66309 68309 --include-visual
uv run --locked osu-skill-lab inspect-visual example.osu --reference-dll $dll --summary-only
```

[Сборка reference](../../tests/reference/README.md).
[Runtime subset, теги и доля сложности](catalogue-segments.md).
