# Текущие задачи

Цель — надёжный поиск osu!standard v14 NoMod по основным скиллсетам.
[Контракт](docs/architecture/catalogue-segments.md) · [Новые навыки](docs/architecture/skill-taxonomy.md) · [Аудит](docs/experiments/skill-audit.md) · [Devlog](docs/devlog/README.md).

## Состояние на 26.12.2026

Рабочий /lab, восемь типов, 339/339 актуальных public maps, 387 exact
snapshots. Pattern v9, classification v3 по доле сложности (≥10%, разрыв
до лидера ≤10 п.п.; независимые группы паттернов и навыков).
Этапы 0–1 завершены. v5 медленные широкие jumps; v6 относительные cutstreams;
v7 short Spaced Streams (+143 spans); v8 общая ось Linear Jumps (30
новых основных тегов, 1 удалённый); v9 cut peaks на границе серии
(+27 spans, основные теги без изменений). Исторические результаты,
миграции и локальный корпус сохранены. Разметка/ML/коллекции удалены.

Для независимых проверок добавлен локальный корпус 6 056 сложностей из
2 356 групп с NoMod SR > 5 (плюс прежние 33 .osu). Отбор исключает
известные базе SHA-256 и заявленные ID наборов. Использовать манифест
групп для split до калибровки, отдельно проверять разметку примеров.
[Результаты отбора](docs/devlog/2026-12-26-local-corpus.md).

## Этап 2. Независимая проверка восьми паттернов

- [ ] Slider Jumps: границы цепочек, движение по слайдеру и прыжок от
  его конца. Beastmode, The Mob, Non-breath oblige.
- [ ] Spaced Bursts: Xevel, Ievan Polkka, irregular timing negatives.
- [ ] Spaced Streams: HONESTY (8.47% нот), RAISE MY SWORD (9.52%),
  Sidetracked Day (1.78%) после v7 имеют основной подтип по сложности.
  Независимо проверить spacing/локальный охват и ошибки parent streams.
  Сравнить индивидуальный порог/долю внутри родителя на holdout.
- [ ] Linear Jumps: семантика новых/потерянных тегов; Act My Age v8
  6.13% нот, 3.42% сложности, много коротких фигур (<5 голов).
- [ ] Cutstreams: Illegal Paradise не подтвердил относительный пик,
  Y/M/K/M 28.47% сложности, Kislorod v6 1.53% нот. Проверить reverse
  wide→tight и соседние пики на независимых кандидатах (прототипы в аудите).
- [ ] Проверить атрибуцию сложности на независимых mapset groups по SR,
  пограничные секции с одной сложной целью, mixed maps, альтернативные
  веса/пороги. Signal [Clarity Pool] и Bookmaker [Corrupt The World]
  (9.24 SR, v9 Streams 8.02%, Jumps 2.18%, без основного тега) —
  разобрать остальную сложность; сопоставить со сквозными навыками.
- [ ] На независимых полностью проверенных диапазонах/картах оценить
  precision/recall/F1 и ошибки всех восьми типов. Split по mapset до
  калибровки, v6/v9 сравнить отдельно по локальным spans и политике тега.
  Проверить 10%/10 п.п. по ожидаемым тегам; не выводить P/R из spot checks.

## Этапы 3–9. Расширение

Сначала несколько прототипов и сравнение плюсов/минусов. Для каждого
навыка — его раздел спецификации, positive/negative/boundary/mixed cases,
точные SHA-256, split по mapset, independent measurement, P/R/F1,
до/после известных карт и охват каталога. Выпускать проверенные навыки.

- [ ] 3. Speed и Stamina — onset NPS, накопление и отдых, short vs sustained.
- [ ] 4. Aim Control, Flow Aim, Precision — скорость/углы/CS, отличие от Jump/Stream.
- [ ] 5. Sliders — path/traversal, повторы/кривизна/выходы, совместимость с Slider Jumps.
- [ ] 6. Rhythm, Finger Control, Alternate — ритм, предполагаемая техника;
  Alternate требует независимого отличия от Jumps/Streams.
- [ ] 7. Reading — effective preempt, overlap/context; contrast equal AR.
- [ ] 8. Tech — локальное пересечение навыков, mixed-map negatives.
- [ ] 9. Общая калибровка, контрольная выборка всех типов, replay,
  поиск/объяснение и пользовательская приёмка. Затем gradual Ranked import.
