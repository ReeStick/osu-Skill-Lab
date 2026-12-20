# Official current calculator

Закреплён NuGet `ppy.osu.Game.Rulesets.Osu 2026.1204.0`
(`95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc`), calculator 20260706.
Требуется .NET SDK 10. Исторический reference в tests/reference
остаётся отдельным проектом .NET 8.

```powershell
dotnet build tests/reference_current/OsuCurrentReference.csproj --nologo -v quiet -p:RestoreLockedMode=true -p:BaseOutputPath="$PWD/.tools/current-reference/bin/" -p:BaseIntermediateOutputPath="$PWD/.tools/current-reference/obj/"
$dll = (Resolve-Path .tools/current-reference/bin/Debug/net10.0/OsuCurrentReference.dll).Path
$env:OSU_CURRENT_REFERENCE_DLL = $dll
$env:OSU_CURRENT_DOTNET = (Get-Command dotnet).Source
uv run --locked osu-skill-lab inspect-official example.osu --reference-dll $dll --strains --perfect-score
```

Для SDK, установленного в отдельном каталоге, подставить полный путь
к его dotnet.exe в сборку, `OSU_CURRENT_DOTNET` и аргумент `--dotnet`.
Сценарий `--score-json` принимает ровно поля great, ok, meh, miss, max_combo,
large_tick_hit, large_tick_miss, slider_tail_hit. См.
[контракт](../../docs/architecture/current-engine.md).

`--collection-probe <fresh-realm-directory> <stable-source-directory> [...]`
используется тестом `tests/unit/test_collection_file.py`. Он вызывает
реальные LegacyImportManager и LegacyCollectionImporter из того же пакета,
проверяет распознавание source folder, импорт MD5 и merge в свежий Realm.
Тест создаёт свои временные каталоги и не требует установленной игры.
