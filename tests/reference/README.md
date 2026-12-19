# Официальный исследовательский эталон

Для локальных исследований требуется .NET SDK 8. Проект использует
NuGet `ppy.osu.Game.Rulesets.Osu` 2025.1013.0 и packages.lock.json.
Сборка из корня в ignored .tools не меняет runtime Python или Docker.

```powershell
dotnet build tests/reference/OsuReference.csproj --nologo -v quiet -p:RestoreLockedMode=true -p:BaseOutputPath="$PWD/.tools/difficulty-reference/reference-bin/" -p:BaseIntermediateOutputPath="$PWD/.tools/difficulty-reference/reference-obj/"
$dll = (Resolve-Path .tools/difficulty-reference/reference-bin/Debug/net8.0/OsuReference.dll).Path
$env:OSU_REFERENCE_DLL = $dll
.venv/Scripts/python.exe -m pytest tests/unit/test_difficulty.py tests/unit/test_geometry.py -q
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-geometry data/unpacked_osu_maps --recursive --reference-dll $dll --min-notes 5 --min-rate 8 --min-spacing-radii 2 --min-wide-fraction 0.5
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-circle-windows data/unpacked_osu_maps --recursive --reference-dll $dll
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-pattern-candidates data/unpacked_osu_maps --recursive --reference-dll $dll
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-gameplay data/unpacked_osu_maps --recursive --reference-dll $dll --summary-only
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-segments data/unpacked_osu_maps --recursive --reference-dll $dll --window-ms 2000 --include-visual
.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-visual data/unpacked_osu_maps --recursive --reference-dll $dll --summary-only
```

Для обновления эталонной таблицы при явной смене ревизии запускайте helper
через `subprocess.check_output(["dotnet", dll], input=fixture_bytes)`.
Синтетические байты задаёт `fixture(name)` в tests/unit/test_difficulty.py;
в difficulty-expected.json сохранены SHA, calculator version и scalars.
Массив effective positions нужен только для исследовательского CLI.
Флаг `--gameplay` у .NET helper включает расширенные geometry/preprocessing
с идентификатором `official-gameplay/2`. Python CLI вызывает его автоматически.
Флаг `--visual` включает effective preempt/fade и schema
`official-visual/2`. При combined segments оба флага передаются одному helper.
Для трёх команд gameplay/segments/visual доступны `--mods HR,DT`,
`--clock-rate 1.35`. CLI проверяет и передаёт контекст reference.
`inspect-pattern-candidates` использует ту же пару опций playback. Сравнение
на публичных закреплённых примерах и команда probe — в [отчёте v2](../../docs/experiments/2026-12-20-pattern-v2.md).
