# Краткая история до v9

Полные журналы этапов в Git 1dd3b32, результаты экспериментов и таймкоды
в [аудите](../experiments/skill-audit.md). Все прогоны целевые, полный
интеграционный набор на этих этапах не подтверждён.

Общие команды: pytest -m "not integration" с pinned .NET 8/10,
целевые PostgreSQL _test tests/integration/test_segments.py,
test_migrations.py и test_batch_worker.py::test_batch_and_upload_share_completed_snapshot;
ruff check/format, mypy, node --test tests/web/*.test.mjs,
node tests/web/catalogue-browser.cjs; docker compose build api,
docker compose up -d --no-build --wait api dispatcher worker.

## 20.12.2026 — catalogue reset (547f1d2, 8933d48)

Удалены разметка/ML/collections, семь ML dependencies, сохранены tables/migrations.
0011 ≥5 heads и v1 20% нот, v5/v6 detector fixes. 57/57 complete (23 pinned,
34 local), 35/35 public. CENSORED!! Jumps 10.63→20.24%; Kislorod Cuts 0→1.53%.
411 unit, 6 target integration, web 4, synthetic/live smoke, import/seek/version
comparison and pagination PASS. Полный pytest до последних изменений прерван
после DB recovery; target повтор PASS. .NET 10 reference rebuilt.
Docker cleanup 4e73b7f8849d/2c37b01b5b08; volumes сохранены.

## 21.12.2026 — спецификация и основные теги v2 (bf6f919, e9f2b43)

14 направлений, 11 upstream pinned files verified, 22 IDs, 13 policy cases,
Discord не проверялся. 0012: 387 compatible snapshots reclassify-catalogue,
repeat +0; 339/339 public, 128 поменяли теги, 118 без основных.
Remote Control Jump 22.696%, Burst 19.539% в обеих выдачах;
Signal Bursts 10.006333% main, NEWGROOVEORDER 9.990485% без тега.
424 unit, 7 target integration, ruff/mypy/web smoke PASS.
Скриншоты main-tags-{before,after}-{remote,signal,below}.png.

## 21.12.2026 — Spaced Streams v7 (4c0fba9)

387 exact inputs, +143 spans на 51 input, 339/339 public, 3 main tags прежние.
HONESTY 6.87→8.47% нот. 426 unit, 6 target integration, web/smoke PASS.
recompute_v7.py (~160 s), screenshots spaced-v6-before.png / spaced-v7-after.png.

## 21.12.2026 — difficulty share v3 (99e7975)

0013, 387 exact inputs; 339/339 public, 148 changed, 87 без тега. Spaced
3→19, Cuts 1→5, 0 изменений spans/coverage. Xevel 11/702 notes, 21.46%
difficulty (Aim 12.50, Speed 8.96 п.п.), 2:08.884–2:09.694, main Spaced.
433 unit, 7 integration, ruff/mypy/web/smoke PASS;
reclassify_difficulty.py (~60 s), screenshots xevel-notes-before.png /
xevel-difficulty-after.png. Локализация внутри 400ms приближённая.

## 21–26.12.2026 — Linear Jumps v8 (eb48f29)

0014, 387 exact inputs; 22/22 independent geometric union, 12 holdout mapsets.
339/339, 30 новых tags/1 removed, 30→59; другие типы совпали.
Vanity Clock 3.95→13.37% difficulty, Stronger Than You 15.49→8.82%.
438 unit, 7 integration, 12 synthetic hits, ruff/mypy/browser PASS.
recompute_v8.py, screenshots linear-v7-before.png / linear-v8-after.png.
Образ 8f5292796eeb; предыдущая проверка 21.12, commit 26.12.
Все screenshots/replay artifacts локально .tools/lab-qa/.
