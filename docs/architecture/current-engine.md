# Official calculator 2026 и score-dependent PP

Status: explicit local CLI and versioned scalar persistence
Date: 2026-12-20

NuGet `ppy.osu.Game.Rulesets.Osu 2026.1204.0` — последняя доступная
версия этого пакета на дату проверки. Nuspec указывает repository SHA
`95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc`. Calculator version
20260706. Официальный клиент 2026.1215.0-lazer указывает SHA
`670af6679e8effa40d08fde85ab6344343d09f19`. Версии пакета, клиента и
расчёта сайта сохраняют собственную идентичность.
[NuGet](https://www.nuget.org/packages/ppy.osu.Game.Rulesets.Osu/2026.1204.0),
[release](https://github.com/ppy/osu/releases/tag/2026.1215.0-lazer),
[calculator](https://github.com/ppy/osu/blob/95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc/osu.Game.Rulesets.Osu/Difficulty/OsuDifficultyCalculator.cs).

## Расчёт

`inspect-official` принимает одну .osu, путь к собранному .NET 10 reference,
совместимые mods и clock rate по PlaybackContext. Доступны difficulty,
`--strains` и отдельно PP:

- `--perfect-score` строит явный гипотетический полный SS, используя
  official score processor для максимальных статистик и combo.
- `--score-json FILE` загружает сценарий полного lazer play с восьмью
  целочисленными полями. great/ok/meh/miss, max_combo, large_tick_hit,
  large_tick_miss, slider_tail_hit. Суммы основных и tick judgements,
  число tails и допустимость combo сверяются с максимумами playable map.
  Accuracy вычисляется из весов результата и AffectsAccuracy официального
  score processor, включая slider ticks и tails. Missed tails вычисляются
  как разность максимального количества и hits. Score context описывает
  агрегированный гипотетический результат, полная проверка физической
  достижимости потребует replay. Classic/stable scoring остаётся отдельной задачей.
- `--strains` возвращает временный массив raw object difficulties из
  навыков official CreateSkills и GetObjectDifficulties. Aim с/без sliders,
  Speed, Reading привязаны к target object index начиная с 1 и file time.
  Первый объект не имеет difficulty hit object в этой ревизии.
  Reading использует собственную итоговую harmonic aggregation и
  преобразование сложности объектов. Raw object values сохраняют исходный
  смысл до этого преобразования и не являются покадровыми значениями PP.

PP-компоненты total/aim/speed/accuracy/flashlight/reading и effective miss
count получены через `OsuPerformanceCalculator.Calculate(score, attributes)`.
[Performance code](https://github.com/ppy/osu/blob/95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc/osu.Game.Rulesets.Osu/Difficulty/OsuPerformanceCalculator.cs).

## Исторические результаты и хранение

Миграция 0008 добавляет nullable reading_difficulty к существующему
`difficulty_snapshots`. Для новой схемы `osu-difficulty/2` допустим
null flashlight, когда official engine не считает этот компонент.
Reading присутствует у complete результата с reading_supported=true.
Исторический rosu-pp 2025 сохраняет прежнюю конфигурацию, identity и числа.

Сценарий `--store` явно сохраняет scalar difficulty snapshot в общем
хранилище и, если рассчитано, performance snapshot в отдельной таблице
`performance_snapshots`. В ней типизированные счетчики сценария, его
accuracy, playable maxima и PP-компоненты. FK ссылается на difficulty,
identity включает её hash, performance schema version и все счетчики
сценария. Повторы идемпотентны; вход и basic result дедуплицируются
прежним репозиторием. Difficulty и performance записываются в одной
транзакции. Downgrade заблокирован при наличии official v2 результатов,
чтобы сохранялась история reading и score contexts.
В массиве difficulty_snapshots текущего REST API доступны новые значения
Reading после миграции. Массовое автоматическое выполнение нового
вычислителя и клиентский PP-интерфейс остаются последующими интеграциями.

SDK 10 установлен и проверен локально, зависимые версии закреплены
packages.lock.json. NuGet audit при restore выявил advisories в транзитивных
AutoMapper 13.0.1 и SixLabors.ImageSharp 3.1.11. Reference используется
для явных локальных расчётов .osu, без media и без подключения в HTTP
runtime. Перед подключением к публичному API оценить обновление зависимостей
и воспроизводимость engine. [Команды сборки](../../tests/reference_current/README.md).
