# 2026-12-19 — Difficulty snapshots и исследование effective geometry

## Выполненные срезы

- Проверен официальный релиз 2026.1215.0-lazer. Python binding 4.0.2
  содержит engine rosu-pp 4.0.1, соответствующий upstream 2025-10-13.
  NuGet 2025.1013.0 имеет тот же commit и используется как эталон.
  [Версии, поля и численная сверка](../experiments/2026-12-19-difficulty-provider.md).
- Миграция 0007_difficulty, CPU adapter, status/provenance и чтение
  результатов в API. Новая batch identity закрепляет версию difficulty;
  ранее принятые batches выполняют прежний профиль.
- Official .NET reference helper и `inspect-geometry` измеряют
  регулярные circle runs после stacking с нормализованным spacing.
  Данные объектов временные.
- Изучены wiki definitions, публичные обсуждения и голоса по картам.
  Получен manifest публичных примеров. Строгий локальный spacing-фильтр
  пропускает несколько рекомендованных карт. Оценка качества тегов
  требует независимых аннотаций участков.
  [Исследование](../experiments/2026-12-19-spaced-stream-research.md).

## Обнаруженные ограничения и исправления

В пустой карте port возвращает NaN aim/speed. Native decoder может
пропустить объект из-за sample fields, которые selective reader
целенаправленно игнорирует. Добавлены состояния unsupported/failed
и проверки перед расчётом. На пяти непустых synthetic fixtures численные
результаты совпали с historical official calculator.

Первый полный тестовый прогон выявил две ошибки в monkeypatched
integration wrappers, не получавших новый параметр include_difficulty.
Исправлена передача параметра в этих тестах. После этого полный запуск
с реальными PostgreSQL и RabbitMQ и .NET reference дал 428 passed.
Опция `dotnet build --locked-mode` не поддержалась .NET 8 SDK.
Использована `-p:RestoreLockedMode=true`.

## Команды проверки

- `.tools/Scripts/uv.exe add rosu-pp-py==4.0.2`, затем
  `.tools/Scripts/uv.exe sync --locked` с локальными UV_CACHE_DIR и
  UV_PYTHON_INSTALL_DIR — успешно.
- `dotnet build tests/reference/OsuReference.csproj --nologo -v quiet -p:RestoreLockedMode=true -p:BaseOutputPath="$PWD/.tools/difficulty-reference/reference-bin/" -p:BaseIntermediateOutputPath="$PWD/.tools/difficulty-reference/reference-obj/"`
  — успешно.
- `.venv/Scripts/python.exe -m ruff check .`, `ruff format --check .`,
  `.venv/Scripts/python.exe -m mypy` — успешно.
- `.venv/Scripts/python.exe -m pytest -q` с отдельными PostgreSQL *_test
  и RabbitMQ containers и переменной OSU_REFERENCE_DLL.
  428 passed в успешном полном прогоне.
  При одновременной повторной сборке Docker три RabbitMQ теста завершились
  по таймауту Queue.Declare. После окончания сборки `check_local_alarms`
  подтвердил отсутствие alarms, последовательный полный прогон снова
  дал 428 passed за 33,20 s. Таймауты тестов и broker не увеличивались.
- `.venv/Scripts/python.exe -m osu_skill_lab.cli inspect-geometry data/unpacked_osu_maps --recursive --reference-dll .tools/difficulty-reference/reference-bin/Debug/net8.0/OsuReference.dll --min-notes 5 --min-rate 8 --min-spacing-radii 2 --min-wide-fraction 0.5`
  — 33 карты, 2212 серий, 69 совпадений, exit 0.
- `.venv/Scripts/python.exe tests/reference/probe_public_examples.py docs/experiments/2026-12-19-spaced-stream-candidates.json .tools/difficulty-reference/reference-bin/Debug/net8.0/OsuReference.dll`
  — восемь принятых карт, одна unsupported_version. Записаны результаты,
  исходники публичных и локальных карт не включены в Git.
- `docker build --tag osu-skill-lab:difficulty-qa .` — успешная сборка
  из существующего Dockerfile с Linux wheel. Тестовый API после upgrade
  вернул 201 на synthetic upload, 200 на повтор, одинаковый complete snapshot.
  Рабочие volumes/контейнеры не мигрировались.
  Повторная сборка финальной версии и запуск с той же тестовой картой
  дали 201 с двумя раздельными identity decoder и одинаковым SR
  0,7202259837981675; повторный upload — 200 с тем же результатом.
  Три собственных временных test containers удалены после проверок.
  По результатам docker inspect всех контейнеров удалён только образ
  `sha256:eb31a2767ed463bc642c673bcab03684b09b94044265429ffeaaeacda6fd97ba`
  (предыдущая QA сборка без ссылок). Сохранены финальный
  `osu-skill-lab:difficulty-qa` (`2c37b01b5b08`), рабочий
  `osu-skill-lab:local` и образы сервисов. Глобальная очистка не выполнялась.

## Оставшиеся задачи

Reading нового upstream, PP, strain timeline и дальнейшие локальные кандидаты.
Перед пользовательским тегом проверить границы паттернов и ошибки на
независимых конкретных участках. Полный M3/M4 остаётся открыт.
