# Проверка распознавания паттернов и поиска карт, 2026-12-20

## Протокол

Аудит исходного v2 и новой экспериментальной версии v3, NM 1×, v14.
Повторно скачиваем только .osu с публичного /osu/{id}, сверяем SHA-256,
обрабатываем в RAM. Закреплённая геометрия osu! 2025.1013.0.
Источники и положительные указания:
[определения тегов](https://osu.ppy.sh/wiki/en/Beatmap/Beatmap_tags),
[исходные 10](2026-12-19-circle-window-examples.json), [13](2026-12-20-pattern-v2-examples.json),
[15 дополнительных карт](2026-12-20-skill-audit.json).
Эти 38 difficulty использованы в диагностике. Новые группы
[holdout](2026-12-20-skill-holdout.json), [transfer](2026-12-20-skill-transfer.json)
и [specialized](2026-12-20-skill-specialized.json) выбраны по внешним указаниям
без подбора по результату v3. Из 68 difficulty 57 обработаны, 11 отклонены
по версии файла (в том числе Airman v9 и Lost v12). v3 сохраняет раздельные
кандидаты и оценку выраженности из уникальных переходов.

## Ошибки v2 и повторная проверка

| Пример | v2 | v3 |
| --- | --- | --- |
| C-TYPE (1620144) | 0 linear | 41 linear, покрытие 72% |
| Vanity Clock (1286225) | 0 linear | 34 linear |
| No oh oh, 26.907 | пропуск linear | совпадение |
| squall, 46.041 | пропуск cutstream | совпадение |
| Signal, 1:18 ± 1 s | пропуск spaced burst | пропуск |
| UNION!!, 3:46.557 | пропуск burst с последней головой слайдера | совпадение |
| HONESTY | 6 spaced bursts внутри длинных стримов | 2 самостоятельных spaced bursts |
| RAISE MY SWORD | 0 cutstream | 2 cutstream, правильность границ требует проверки |

Источник UNION!!: [обсуждение](https://osu.ppy.sh/beatmapsets/2532902/discussion/5600010/timeline/total),
#5498999. В том же обсуждении jump 3:47.952 найден обеими версиями.
На новых группах [Hold Up Your Hearts](https://osu.ppy.sh/beatmapsets/2279760/discussion/4859465/timeline/total)
#4758837, указание на бёрст 46.949: v2 пропуск, v3 совпадение.
[Make You Whole](https://osu.ppy.sh/beatmapsets/2332632/discussion/5054932/timeline/total)
#4915699: два исторических указания на jump в 453668 и 457493
пропущены обеими версиями. Ревизии в обсуждениях могут отличаться от
зафиксированных байтов. Наличие срабатывания по точке не оценивает полноту диапазона.

## Оценка

Минимум 5 наблюдавшихся голосов за тег конкретной difficulty. Доли ниже
показывают наличие кандидата хотя бы один раз среди weak positives.
Отсутствие голоса остаётся unknown.

| Паттерн | Разработка, v2 → v3 | Новые holdout/transfer, v2 → v3 |
| --- | --- | --- |
| jump | 11 → 11 / 13 | 6 → 6 / 7 |
| linear_jump | 0 → 3 / 4 | 0 → 3 / 4 |
| stream | 14 → 14 / 14 | 7 → 7 / 7 |
| spaced_stream | 7 → 7 / 7 | 5 → 5 / 6 |
| burst | 11 → 11 / 11 | 10 → 10 / 10 |
| cutstream | 6 → 7 / 10 | 0 → 0 / 1 |

Burst/spaced burst в v3 рассчитываются по целой регулярной группе тапов;
границы могут включать последнюю голову слайдера. Linear входит также в
агрегацию jump. C-TYPE поэтому попадает в общий поиск jump с покрытием 72%.

Новые 18 обработанных holdout/transfer: количество известных положительных
совпадений среди первых 10 (или всех при меньшей выдаче), остальные неизвестны.

| Паттерн | Выраженность | Только покрытие | BPM | SR |
| --- | ---: | ---: | ---: | ---: |
| jump | 6 | 6 | 4 | 4 |
| linear_jump | 3 | 3 | 2 | 1 |
| stream | 6 | 6 | 7 | 5 |
| spaced_stream | 5 | 5 | 6 | 5 |
| burst | 9 | 9 | 7 | 7 |
| cutstream | 0 | 0 | 1 | 0 |

Преимущество комбинированного score над простым покрытием пока не обнаружено.
Для spaced burst из двух дополнительных рекомендаций найден Xevel,
Ievan Polkka x Fubuki остаётся пропуском. Beastmode содержит slider jumps,
покрытие последовательностей 11.13%. Слайдерный поиск остаётся широким.
Положительная выборка и недостаток полностью просмотренных диапазонов
не позволяют определить precision/recall/F1 на реальных картах и
Precision@10/NDCG@10. Синтетические контрольные карты дают TP=11, FP=0,
FN=0 по 8 типам при IoU ≥ 0.5 (считались именно последовательности
slider jump). Это проверка правил на заданных формах.

## Воспроизведение

```powershell
$ref = '.tools/difficulty-reference/reference-bin/Debug/net8.0/OsuReference.dll'
$manifests = Get-ChildItem docs/experiments/2026-12-20-skill-*.json | Select-Object -ExpandProperty FullName
.venv/Scripts/python -m tests.reference.evaluate_skill_search $ref docs/experiments/2026-12-19-circle-window-examples.json docs/experiments/2026-12-20-pattern-v2-examples.json @manifests | Set-Content -Encoding utf8 .tools/skill-evaluation.jsonl
.venv/Scripts/python -m tests.reference.report_skill_search .tools/skill-evaluation.jsonl --manifests 2026-12-20-skill-holdout.json 2026-12-20-skill-transfer.json
.venv/Scripts/python -m tests.reference.skill_controls $ref
```

Опциональный --grades принимает JSON {kind: {beatmap_id: 0|1|2}}.
0 — отсутствие, 1 — эпизодический, 2 — выраженный навык. Для полной оценки
необходимо независимое ревью всей оценочной выборки. Метрики с пропусками
в grades возвращают null. Правила и ранжирование остаются экспериментальными.
