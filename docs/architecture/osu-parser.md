# Reader, raw features и локальный корпус

`analysis/parser.py`: bytes → immutable ParsedBeatmap, версия
osu-standard-v14/1. Только UTF-8 с BOM или без, v14 standard (Mode default 0).
Секции Difficulty, TimingPoints, HitObjects обязательны, пустые HitObjects
допустимы. General/Metadata/Difficulty/TimingPoints/HitObjects читаются выборочно;
Editor, Events/breaks, Colours, hitsounds, media и storyboard игнорируются.
Никакого I/O ресурсов из ссылок карты. Полная client validation не выполняется.

- AR default OD, StackLeniency 0.7; HP/CS/OD/AR 0–10, multiplier/tick rate >0.
  Metadata может быть пустой, claimed IDs 0/-1/отсутствие → None.
  Finite numbers abs≤10¹²; full-line // comments, duplicate используемых
  секций/ключей и inline numeric comments отклоняются.
- Red timing uninherited=1, beat_length>0, BPM=60000/beat_length; green
  uninherited=0, beat_length<0 (raw inverse SV, BPM=None).
  Хотя бы одна red line, offsets по порядку, равные offsets stable, отрицательные
  допустимы. Samples/volume пропускаются. NaN SV отклоняется.
- Circles/sliders/spinners по type bits; mixed/unknown types и mania hold
  отклоняются. Stable sort по onset с warning hit_objects_stably_sorted,
  line numbers и raw flags сохранены. Координаты/время raw.
  Slider B/C/L/P, anchors включают head и повторы, spans=slides=repeat+1,
  pixel_length одного прохода; reader не вычисляет curve/traversal/duration.
  Spinner end≥start.
- Default limits: 4 MiB/file, 65 536 chars/line, 100 000 objects и timing points,
  2048 anchors/slider и 100 000/map, 9000 spans. Лимиты входят в identity.

`analysis/features.py`, basic-raw/1: 22 typed scalar values. Все objects
по onset дают counts, first/last start и span; Red BPM extrema по всем red
timings. Heads H = circles/slider heads без spinner; spinner не разрывает
соседние raw head pairs. Intervals = next onset − previous, Euclidean
raw head distance в px без CS/stacking/mods. Slider head, не endpoint.
Пустые агрегаты NULL, count=0; simultaneous head interval=0 (измерено).
Effective geometry и strain измеряются [отдельно](gameplay-measurements.md).

```powershell
uv run --locked osu-skill-lab inspect-osu tests/fixtures/analytic-v14.osu
uv run --locked osu-skill-lab inspect-osu data/unpacked_osu_maps --recursive
uv run --locked osu-skill-lab extract-osz tests/unlabeled_osu_maps
uv run --locked osu-skill-lab extract-osz 'path/to/set.osz' --output-dir data/custom
```

inspect-osu JSONL stdout, structured errors stderr; directory recursion
только --recursive. Exit 0 all success, 1 any error/empty dir, 2 args.
extract-osz: directory nonrecursive, only .osu, output
data/unpacked_osu_maps/<archive-sha256>/manifest.json + indexed <osu-sha>.osu.
Stream-copy archive, validate CRC/content/limits, atomic rename same FS.
Имена выходов генерируются, source ZIP paths metadata; manifest v1/extractor v1
hashes, limits, original members. Retry сверяет manifest и SHA/size, конфликт
не перезаписывается. Default limits 128 MiB archive, 10k entries, 256 osu,
4 MiB each, 16 MiB total. STORED/DEFLATE; encrypted entries, symlinks,
unsafe paths, duplicate names case-insensitive отклоняются. Media не извлекаются.
Output root доверенный, возможен .extract-* после crash, автоматического
удаления корпуса нет. Извлечение не проверяет ruleset/format — это reader.
Пользовательские файлы и папку игры не изменять.

[osu! format](https://osu.ppy.sh/wiki/en/Client/File_formats/osu_(file_format)),
[decoder](https://github.com/ppy/osu/blob/master/osu.Game/Beatmaps/Formats/LegacyBeatmapDecoder.cs).
