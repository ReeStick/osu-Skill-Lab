# 2026-12-19 — Выбор difficulty provider

## Ревизии

| Артефакт | Проверенная идентичность |
| --- | --- |
| Актуальный публичный lazer release | 2026.1215.0-lazer, `670af6679e8effa40d08fde85ab6344343d09f19`, calculator version 20260706 |
| Python release | rosu-pp-py 4.0.2 |
| Rust engine | rosu-pp 4.0.1, crate VCS SHA `27a67242cad155a2767f5a25a423ca4ec3e3c274` |
| Decoder | rosu-map 0.2.1 по Cargo.lock wrapper |
| Upstream порта | osu! `28c846b4d9366484792e27f4729cd1afa2cdeb66` (2025-10-13), osu-tools `ab97b64f60901952926b2121ddffb8976d7f8775` |
| Эталон порта | NuGet ppy.osu.Game.Rulesets.Osu 2025.1013.0, repository commit совпадает с upstream порта |

Проверены опубликованный [sdist](https://pypi.org/project/rosu-pp-py/4.0.2/),
его Cargo.lock и [crate](https://crates.io/crates/rosu-pp/4.0.1).
SHA-256 crate совпадает с lock и crates.io
`697808a7bff3a12f18f519c7111de1df1846ae5b937561d56117658626cab978`.
Связь upstream заявлена в README этого crate. Содержимое wheel не является
самостоятельным доказательством состава Rust сборки. Версия расчёта сайта
не установлена.

## Поля и различия

Источники по фиксированным SHA:
[официальный calculator 2026](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game.Rulesets.Osu/Difficulty/OsuDifficultyCalculator.cs),
[attributes](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game.Rulesets.Osu/Difficulty/OsuDifficultyAttributes.cs),
[preprocessing](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game.Rulesets.Osu/Difficulty/Preprocessing/OsuDifficultyHitObject.cs),
[performance calculator](https://github.com/ppy/osu/blob/670af6679e8effa40d08fde85ab6344343d09f19/osu.Game.Rulesets.Osu/Difficulty/OsuPerformanceCalculator.cs).
Для порта [difficulty](https://github.com/MaxOhn/rosu-pp/blob/27a67242cad155a2767f5a25a423ca4ec3e3c274/src/osu/difficulty/mod.rs),
[strains](https://github.com/MaxOhn/rosu-pp/blob/27a67242cad155a2767f5a25a423ca4ec3e3c274/src/osu/strains.rs)
и опубликованный rosu_pp_py.pyi.

| Величина | Python | Смысл и покрытие |
| --- | --- | --- |
| StarRating | stars | SR карты, безразмерный; формулы 2025 |
| AimDifficulty | aim | Компонент rating карты, безразмерный; есть |
| SpeedDifficulty | speed | Компонент rating карты, безразмерный; есть |
| FlashlightDifficulty | flashlight | В порте 0 при отсутствии FL; текущий official возвращает nullable |
| ReadingDifficulty | reading | В osu!standard у этого порта отсутствует; поле binding используется для другого ruleset |
| Aim without sliders | slider_factor | Отношение rating; отдельного rating нет |
| Strain по времени | Difficulty.strains | Aim, aim_no_sliders, speed, flashlight, пики секций по 400 мс; не SR секции. Начальный offset требует отдельной сверки |
| Jump/TravelDistance, Angle, travel time | отсутствуют | Промежуточные значения объекта; расстояния нормализуются preprocessing, времена в мс, угол в радианах |
| PP | Performance | Отдельный расчёт со score context, включая hit results/combo и совместимость |

Выбор первого адаптера — rosu-pp-py 4.0.2, scope NoMod, rate 1×, lazer
semantics, osu!standard. Он даёт проверяемый исторический SR/aim/speed.
Reading 2026 и эффективные позиции объектов требуют другого адаптера.
Пики strain не включаем в хранение до проверки начала секций и scope.
Проверка numerical parity выполняется с NuGet 2025.1013.0.

## Результат сравнения и smoke

Эталонный helper `tests/reference/OsuReference.csproj` использует .NET 8 и
закреплённый официальный пакет с lock. Версия calculator 20250306.
Синтетические expected с SHA входа записаны в
`tests/reference/difficulty-expected.json`; сравнение выполняется
`tests/unit/test_difficulty.py`. SR/aim/speed/flashlight/slider_factor
совпали численно на пяти непустых картах (одиночный круг, серия, джампы,
slider repeat, переход после слайдера); max_combo совпал точно. Допуск
1e-5 relative и 1e-7 absolute рассчитан на возможные различия float между
платформами, фактическое отклонение полученных значений — 0.
Пустая карта выявила расхождение: official SR=0, aim/speed=0, порт SR≈0,138,
aim/speed=NaN. Адаптер возвращает unsupported. Файл analytic-v14.osu
выявил другой важный случай — игнорируемые sample поля могут привести
к тому, что native decoder пропускает строки. Такие входы отклоняются
стадией difficulty, basic analysis сохраняется.

На 33 локальных .osu в одном процессе все difficulty complete.
Длительность engine p50 ≈4,94 ms, max ≈15,12 ms. Полный `prepare_analysis`
p50 ≈12,55 ms, p95 ≈55,06 ms (exclusive quantiles), max ≈108,83 ms.
Это малый локальный smoke без очереди/импорта/commit и без оценки p99/SLA.
Подтверждена сборка Linux с закреплённым wheel и upload через API.

Ближайший доступный из проверенного NuGet index новый пакет
2026.1204.0 имеет repository commit `95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc`
и target net10.0. Его численные результаты пока не сравнивались;
локально установлен .NET 8. Для актуального Reading предстоит срез
официального вычислителя с новой identity.
