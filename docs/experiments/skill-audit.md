# Skill audit — 20–26.12.2026

Pinned 23 публичные v14 сложности: [skill-cases.json](skill-cases.json).
Голоса за gameplay-теги служат выбором кандидатов. Определения сверяются
с [Aim PP #32794](https://github.com/ppy/osu/discussions/32794),
[PP #16122](https://github.com/ppy/osu/discussions/16122),
[official difficulty](https://github.com/ppy/osu/tree/2026.1215.0-lazer/osu.Game.Rulesets.Osu/Difficulty)
и источниками [спецификации](../architecture/skill-taxonomy.md).
Номинации/верификация исключены. Spot checks подтверждают измерения,
но map-level P/R/F1 пока неизвестны.

```powershell
.venv/Scripts/python.exe tests/reference/audit_map_skills.py $dll docs/experiments/skill-cases.json
.venv/Scripts/python.exe -m tests.reference.skill_controls $dll
```

Синтетика: 12 попаданий, без FP/FN на простых контролях.
Полные replay v7/v8/v9 и классификации v3: 387 exact inputs (339 публичных),
372 локальных по SHA-256 + 15 official SHA-verified. Не сохранять raw bytes.
Holdout v8/v9: seed 20261221, 12 новых mapsets, по 3 из SR <4, 4–<5,
5–<6, ≥6, выбор до оценки. Локальные операционные artifacts .tools/lab-qa:
v6-catalogue-inputs.json, v6-local-sources.json, linear-v8-heldout.json,
recompute_v7.py/v8.py/v9.py, replay results JSONL, prototype_cutstream.py.
Полные исходные отчёты и промежуточные расчёты — Git 1dd3b32.

## v5/v6 — исходные кандидаты

Note coverage при исторической политике v1 (20%).
| Навык | Проверенные кандидаты и измеренная доля v6 | Вывод |
| --- | --- | --- |
| Jumps | Jump Training #1 23.0%, Vanity Clock 24.3%, Act My Age 23.1%, Remote Control 22.7%, Punish 50.1%, DEAFHEAVEN 62.5% | v4 не давал тега первым трём и не видел Jump Training #1; замедленные широкие переходы теперь покрываются |
| Linear Jumps | DEAFHEAVEN 20.3%, Vanity Clock 2.4%, Act My Age 0.7% | У двух кандидатов обнаруживаются только небольшие осевые серии; проверить пропуски на карте |
| Streams | HONESTY 66.4%, RAISE MY SWORD 46.9%, Sidetracked Day 35.2%, Cellar of Ghosts 68.7% | Основной тег появляется у всех четырёх |
| Spaced Streams | HONESTY 6.9%, RAISE MY SWORD 9.1%, Sidetracked Day 1.4% | Подтип присутствует локально, ниже 20%; требуется проверить определение spacing/границы |
| Bursts | there are no angels here. 40.6%, wasting my time 31.7%, Xevel 27.4% | Срабатывает основной тег; Xevel также Streams 24.8% |
| Spaced Bursts | Xevel 1.3%, Y/M/K/M 1.5%, Non-breath oblige 10.8% | Локальные совпадения есть, подтип не присвоен |
| Cutstreams | Y/M/K/M 7.3%, Illegal Paradise 0%, Kislorod 1.53% | v6 исправляет локальные пропуски Kislorod, общий тег по-прежнему отсутствует |
| Slider Jumps | Zankoku na Tenshi no These 22.2%, State Of Mind 21.7%, The Mob 6.3%, Beastmode 3.8% | Первые два имеют тег; остальные локальные совпадения |

v5: Jump Training #1, 94224 мс, 12 голов, dt 227–228, spacing 139–185 px.
Старый rate≥5/с пропускал; новый 3.5 радиуса, 12 радиусов/с, ≥3/с,
75% широких шагов. Contrast Sidetracked Day 0.3%, Cellar of Ghosts 0.6%,
RAISE MY SWORD 3.7% jumps; HONESTY 14.9%.

v6: Kislorod 335506/338281/349380 мс, 7 шестинотных серий dt87,
4–6→55–59 px, относительный peak≥2 и rise≥1.25r. Cutstreams
0→1.53% нот, We Could Get More Machinegun 2.51→3.62%; прочие 21 unchanged.

### Spot checks (v6; три на тип)

| Тип | ID и начало (ноты) | Наблюдение |
| --- | --- | --- |
| jump | 3082727 @94224 (12), 1286225 @24517 (10), 6017835 @237994 (23) | Регулярные широкие переходы 143–250 ms |
| linear_jump | 1286225 @209714 (5), 4731228 @98227 (5), 5234131 @118116 (25) | Почти осевые развороты; медианный поворот 150.6–160.6° |
| stream | 2079597 @212035 (100), 1860169 @283109 (88), 4746232 @266968 (92) | 79–82 ms, близкие расстояния |
| spaced_stream | 2079597 @261251 (29), 1860169 @713 (56), 3079151 @272698 (18) | Регулярная серия с широким spacing около 70–81 px |
| burst | 1093605 @19920 (9), 2612742 @31675 (9), 2615748 @12370 (9) | 70–82 ms, 19–25 px, конечная голова слайдера |
| spaced_burst | 3079151 @27806 (5), 2615748 @64262 (9), 3912664 @143555 (9) | 79–102 ms, большинство переходов широкие; последний пример неоднородный |
| cutstream | 3079151 @150410 (6), 2664322 @116931 (6), 3912664 @157339 (6) | 35→96→35, 10→105→10, 7→227→6 px |
| slider_jump | 1694106 @59815 (13), 3119295 @201610 (15), 1746034 @296640 (9) | Цепочки слайдеров, медиана tail spacing 7–8.9 радиуса и gap 100–200 ms |

Контрасты: плотные bursts против jumps/spaced bursts, медленные jumps
против streams, длинные streams против bursts, равномерные streams против
cuts, circle-only jumps против slider jumps. Первые 10 голов длинных
серий проверены direct geometry; slider exits — effective tail.

## Spaced Streams v7

Причина: после классификации 5–9 голов как spaced_burst внутри длинного
stream этот подучасток отбрасывался при восстановлении standalone bursts.
Синтетика CS4, dt80, x=18 + 4×15px + 4×85px + 5×15px, y120. v6 Stream
[0,13], Cutstream [2,6]; v7 Spaced Stream [3,9] (7 голов). Независимые
5-head окна в существующих длинных streams: ≥3/4 spacing≥2r, ≤1/4 ≥5r,
rate≥8/с, max/min dt≤1.1, median angle≤60°, ≤1 угол≥90°.

| Карта (ID) | v6 Spaced Streams | Дополнительные головы | Возможный прирост, п.п. | Пример начала, мс |
| --- | ---: | ---: | ---: | ---: |
| HONESTY (2079597) | 6.87% | 37 | 1.60 | 195413 |
| RAISE MY SWORD (1860169) | 9.13% | 11 | 0.39 | 266299 |
| Sidetracked Day (4746232) | 1.39% | 6 | 0.40 | 284442 |
| Cellar of Ghosts (5704969) | 0% | 0 | 0 | — |
| Jump Training #1 (3082727) | 0% | 0 | 0 | — |
| there are no angels here. (1093605) | 0% | 0 | 0 | — |
| Xevel (2615748) | 1.57% | 0 | 0 | — |

Точные spacing/dt: HONESTY 195413–195737 [1.81,2.04,2.05,2.05], 81ms;
RAISE MY SWORD 266299–266625 [1.99,2.22,2.24,2.21], dt81–82;
Sidetracked Day 284442–284761 [1.74,2.02,2.01,2.01], dt79–80.

| Карта | v6, % | v7, % | Восстановленный участок, мс |
| --- | ---: | ---: | --- |
| HONESTY (2079597) | 6.868 | 8.467 | 195413–195900, 7 голов |
| RAISE MY SWORD (1860169) | 9.133 | 9.520 | 266299–266706, 6 голов |
| Sidetracked Day (4746232) | 1.386 | 1.782 | 284442–284840, 6 голов |
| Kislorod (1459311) | 0 | 0.183 | локальный новый участок |
| We Could Get More Machinegun (2664322) | 1.593 | 3.431 | локальные новые участки |
| The Mob (3119295) | 0 | 0.494 | локальные новые участки |
| Jump Training #1, Cellar of Ghosts, there are no angels here. | 0 | 0 | — |
| Xevel (2615748) | 1.567 | 1.567 | без добавлений |

Replay: 143 новых spans на 51 входе, 42/339 public с ростом coverage,
локальные совпадения 35→54, основных spaced tags 3→3. Другие диапазоны
совпали. Низкое покрытие и parent FN остаются в TASKS.

## Гипотеза индивидуальных весов

339 public inputs v6, медианы среди ненулевых; распределение результатов
детектора (не независимые эталоны), SR/sample bias и подтверждённые FN.

| Паттерн | Локальные совпадения | Покрытие ≥10% | Основной тег | Медиана положительных, % |
| --- | ---: | ---: | ---: | ---: |
| Jumps | 245 | 115 | 105 | 9.18 |
| Linear Jumps | 130 | 17 | 17 | 1.85 |
| Slider Jumps | 185 | 24 | 22 | 2.85 |
| Streams | 157 | 65 | 53 | 7.51 |
| Spaced Streams | 35 | 3 | 3 | 2.04 |
| Cutstreams | 54 | 3 | 1 | 1.59 |
| Bursts | 244 | 146 | 108 | 12.83 |
| Spaced Bursts | 92 | 14 | 13 | 2.29 |

| Диапазон SR | Карт | Jumps (>0) | Streams (>0) | Spaced Streams (>0) |
| --- | ---: | ---: | ---: | ---: |
| <4 | 75 | 6 | 0 | 0 |
| 4–<5 | 36 | 24 | 5 | 0 |
| 5–<6 | 59 | 52 | 21 | 0 |
| ≥6 | 169 | 163 | 131 | 35 |

Spaced >0 у 21/35 карт с основным Streams; median доля Spaced внутри
Streams 10.34%; 6/23 pinned и 29/316 прочие. v7 вариант parent main
Streams + ≥5% всей карты и ≥10% parent даёт 6 вместо 3. Дополнительные:
HONESTY 8.47/12.74%, RAISE MY SWORD 9.52/20.32%, третья 5.86/11.95%.
Это sensitivity diagnostic; до альтернативных порогов проверить v3 difficulty share.

## Классификация v3 — доля сложности

По решению владельца (Xevel) — additive mass 400-мс секций Aim/Speed,
[формула](../architecture/catalogue-segments.md#доля-расчётной-сложности).
Идентичные spans v7, note coverage сохранён.

| Карта / навык | Доля нот v7, % | Доля сложности v3, % |
| --- | ---: | ---: |
| Xevel / Streams | 24.79 | 57.02 |
| Xevel / Spaced Streams | 1.57 | 21.46 |
| Xevel / Bursts | 27.35 | 16.49 |
| HONESTY / Spaced Streams | 8.47 | 52.62 |
| RAISE MY SWORD / Spaced Streams | 9.52 | 81.96 |
| Sidetracked Day / Spaced Streams | 1.78 | 17.25 |
| Jump Training #1 / Jumps | 22.98 | 56.50 |
| Vanity Clock / Jumps | 24.35 | 49.78 |
| Act My Age / Jumps | 23.07 | 39.40 |
| there are no angels here. / Bursts | 40.56 | 34.54 |
| Y/M/K/M / Cutstreams | 7.33 | 28.47 |
| Non-breath oblige / Jumps | 10.37 | 43.34 |

Xevel 6.12 SR: Streams/Spaced Streams вместо Streams/Bursts, Spaced
37.6% вклада parent. HONESTY/RMS/Sidetracked получили Spaced main.
148/339 изменили теги, 87 без тега; все 387 прежних spans/coverage совпали.
Native Aim/Speed rating восстановлен из peaks в series/jumps/slider_transition
с abs tolerance 1e-8. Локализация внутри секции приближённая, надёжность
одного пика и mixed sections ещё проверить.

| Тег | Доля нот v2 | Доля сложности v3 |
| --- | ---: | ---: |
| Jumps | 105 | 120 |
| Linear Jumps | 17 | 30 |
| Slider Jumps | 22 | 19 |
| Streams | 53 | 71 |
| Spaced Streams | 3 | 19 |
| Cutstreams | 1 | 5 |
| Bursts | 108 | 108 |
| Spaced Bursts | 13 | 25 |

## Linear Jumps v8

8 pinned: direct effective spacing, speed, turn, dt; compare 3–4 heads
(ниже минимума), 5-head local turns with ≥3 wide, shared axis modulo180
с 4 wide или ≥3. Дополнительные головы вне v7, п.п.:

| Карта | v7 Linear, % | Короткие окна, п.п. | ≥3 широких локально, п.п. | Общая ось (4), п.п. | Общая ось (≥3), п.п. |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vanity Clock (1286225) | 2.36 | 11.35 | 0 | 3.78 | 3.90 |
| Act My Age (4731228) | 0.67 | 12.93 | 1.33 | 0.80 | 2.80 |
| DEAFHEAVEN (5234131) | 20.30 | 19.95 | 2.18 | 8.26 | 9.98 |
| Jump Training #1 (3082727) | 0 | 3.63 | 0 | 0 | 0 |
| HONESTY (2079597) | 2.25 | 6.61 | 0 | 1.43 | 1.43 |
| RAISE MY SWORD (1860169) | 0.18 | 1.30 | 0.18 | 0 | 0.18 |
| Sidetracked Day (4746232) | 0 | 1.06 | 0 | 0 | 0 |
| Cellar of Ghosts (5704969) | 0 | 0 | 0 | 0 | 0 |

Vanity Clock 129614–130214: [4.83,4.82,5.32,5.13]r, turn 164.6/-136.2/164.2°,
axis≤22°. Act My Age 68527–69127: [6.31,5.21,2.91,5.95]r, axis25.9°.
4-wide пропускает короткий шаг, local turns игнорирует cumulative drift.
Выбран ≥3 wide из 4, общий max deviation≤30°, split merged span при drift.

| Карта | Ноты v7→v8, % | Сложность v7→v8, % | Основной Linear Jumps |
| --- | --- | --- | --- |
| Vanity Clock (1286225) | 2.36→7.33 | 3.95→13.37 | появился |
| Act My Age (4731228) | 0.67→6.13 | 0.55→3.42 | отсутствует |
| Remote Control (774965) | 2.13→4.35 | 6.37→14.19 | появился |
| Punish (6017835) | 10.15→19.65 | 12.98→27.09 | сохранён |
| DEAFHEAVEN (5234131) | 20.30→35.44 | 21.58→27.04 | отсутствует |
| HONESTY (2079597) | 2.25→5.96 | 17.50→21.73 | отсутствует |
| Sidetracked Day (4746232) | 0→0 | 0→0 | отсутствует |
| Cellar of Ghosts (5704969) | 0→0 | 0→0 | отсутствует |

387 exact inputs; +5156/−529 unique public linear heads на 174 картах,
main Linear 30→59 (30 новых, 1 потерянный). Прочие семь диапазонов и
основные теги совпали. Stronger Than You (2324999) 15.49→8.82% difficulty,
удалён 95914–97139 (9 heads, 6.673% сложности): axis 78.58°,
каждое 5-head окно 33.70–34.04°. Vanity Clock removed 216464–217064
(41.82°), Act My Age 98227–98827 (43.62°). Новые значимые:
Vanity Clock 141614–142214 (29.93°, 6.026%), 238664–239564
(26.13°,4.505%), Act My Age 92677–93427 (15.59°,2.175%).
Independent atan2/shortest containing arc на 22 сложностях (10 contrasts +
12 holdout), head union 22/22, 56 spans на 7 holdout, deviation≤1e-6°.
Семантическая проверка ожидаемых тегов остаётся открытой.

## Cutstreams v9

Прототипы: 23 pinned + 12 holdout, 6 synthetic. v8 шестинотный peak
(2 side steps each) и tight→wide. Five-head peak 1+2 sides в regular run,
ratio≥2, rise≥1.25r, positive sides<5r, long-side turn≤90°, rate≥8/с.

| Вариант | Дополнительные карты / участки / головы | Результат |
| --- | ---: | --- |
| 5 голов на границе регулярной серии | 1 / 2 / 7 | Обнаруживает пик с доступным контекстом, исключает соседние пики; принят |
| 5 голов в любом месте | 4 / 14 / 44 | Находит больше кандидатов, но ошибочно игнорирует соседний широкий шаг в синтетическом контрпримере |
| Обратное изменение wide→tight | 3 / 6 / 22 | Измеряет резкое сужение, но требуется отдельное семантическое подтверждение Cutstreams |

Unrestricted false peak в synthetic [40,150,160,270,280,290], dt80:
контекст теряет соседний широкий шаг. Boundary only принят. Equal
spacing/rhythm break без добавлений, six-head unchanged. Reverse
wide→tight в 2197185: 3.524→13.324% difficulty, main tag absent;
семантически проверить. Unrestricted Y/M/K/M 28.473→30.870%,
boundary 28.473%. Все три варианта сохранили main Cutstreams на 35.

We Could Get More Machinegun (2664322) 123494–123869 и 124806–125181
перед slider head: [0.28,0.26,2.15,0.26]r и [0.26,0.30,2.14,0.26]r,
dt93–94, ratios7.63/7.26, 11→13 spans, 1.856897→1.857062% difficulty.
Illegal Paradise: 100 fast 6-head windows, 55 с side context,
0 relative peak, max ratio1.06 @64567. FN не подтверждён.

Replay: 27 новых spans на 14 inputs (12 public), +130 heads.
Все прежние cuts и другие 7 диапазонов сохранены; доли меняются
только у Cutstreams и parent Streams. Основные теги 387/387 совпали.
Bookmaker [Corrupt The World] (2479479) 0.000005→8.022507% difficulty,
6 добавленных spans, 85–87ms, long-side turn63.03–68.00°;
прямые effective coordinates подтвердили все шесть. Три крупнейших:
| Участок, мс | Четыре расстояния в радиусах | Отношение пика | Вклад сложности, % |
| --- | --- | ---: | ---: |
| 148940–149283 | 2.357, 2.299, 5.254, 2.293 | 2.229 | 1.1573 |
| 150311–150654 | 2.357, 2.299, 5.587, 2.293 | 2.370 | 2.5741 |
| 209283–209626 | 2.313, 2.341, 5.360, 2.341 | 2.289 | 3.9741 |
Основного тега нет (<10%). Пример для проверки остальной сложности.
