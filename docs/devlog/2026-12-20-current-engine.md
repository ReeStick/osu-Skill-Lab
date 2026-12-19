# 2026-12-20 — Official 2026, Reading и score PP

Второй из трёх последовательных пунктов TASKS. Проверены GitHub latest
2026.1215.0-lazer и официальный NuGet flatcontainer: последняя доступная
сборка ruleset package 2026.1204.0. Nuspec подтвердил SHA
95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc, calculator 20260706.
Скачан .NET SDK 10.0.405 из official release metadata, SHA-512 проверен,
извлечён в ignored .tools/dotnet10. Reference проект и packages.lock.json
сохранены отдельно от .NET 8 baseline. Restore/build выдали предупреждения
NuGet audit о AutoMapper 13.0.1 и ImageSharp 3.1.11, см.
[контракт](../architecture/current-engine.md). Первый build потребовал
уточнить доступ override GetSkin в новой ревизии, сборка затем успешна.

Реализован `inspect-official`: actual Reading, raw local aim/speed/reading
strains, score-dependent PP для явно заданных lazer statistics или SS.
Миграция 0008 с Reading и отдельной performance table, optional store
в общей транзакции. В первой интеграционной проверке Alembic дважды
применил naming convention при DROP constraint, исправлено через op.f.

## Проверки

- `.tools/dotnet10/dotnet.exe build tests/reference_current/OsuCurrentReference.csproj`
  с locked restore и output/intermediate в .tools/current-reference.
- `pytest -q tests/unit/test_official_engine.py tests/unit/test_difficulty.py`
  в общей проверке 12 unit-тестов прошли. Проверены Reading, отсутствующий
  Flashlight, strains alignment, score identity, SS, tick/tail misses,
  недопустимые counts и custom rate. Синтетический jumps: SR 2,4060058,
  Reading 0,8337949, SS PP 34,6738907.
- `pytest -q --tb=short tests/integration/test_migrations.py tests/integration/test_official_persistence.py tests/integration/test_analysis_persistence.py`
  с реальным изолированным PostgreSQL 17 — 18 passed.
  Сохранены историческая запись и две score scenarios новой difficulty.
  Повтор CLI `inspect-official --perfect-score --store` на синтетической
  карте вернул те же analysis_id/performance_id, count performance rows = 1.
- 33/33 локальные карты обработаны с current strains и SS scenario за
  12,76 с wall time. Reading 0,2791–2,5908. 26367 локальных object values
  на компонент. Engine subprocess p50 355,74 мс, max 522,48 мс.
  Разница SR относительно historical port от −0,12457 до +0,54772.
- Runtime образ не пересобирался. Новая запись подключена явно через CLI.
  Сырой .osu и массивы объектов/strains не сохраняются в БД.
