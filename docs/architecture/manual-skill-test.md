# Ручная проверка анализатора через /lab

## Запуск

В PowerShell из корня репозитория, после запуска Docker Desktop:

```powershell
docker compose up -d --build --wait api dispatcher worker
docker compose ps -a
Invoke-RestMethod http://localhost:8000/health/ready
```

Compose выполнит миграции, в том числе 0010_map_skills. Открой
[http://localhost:8000/lab](http://localhost:8000/lab).
Если в .env задан другой API_PORT, используй этот порт.
В Docker reference DLL уже включён в образ.

## Проверка на картах

1. Скачай нужные difficulty. Для анализа и проверки таймкодов нужен .osu
   из архива .osz, а для воспроизведения со звуком можно отдельно приложить audio.
   Можно использовать ссылку https://osu.ppy.sh/osu/ID для получения .osu.
2. Загрузи несколько .osu через кнопку импорта в каталоге /lab.
   Для прошедших старый анализ файлов повтори импорт исходных байтов.
   Старые результаты сохранятся, появится текущий профиль NM.
3. Оставь текстовый поиск пустым, выбери «Скиллсет карты · эксперимент» и
   сравни порядок карт и долю переходов. Для каждой карты открой
   таймлайн, проверь выбранный участок в preview.
4. Для проверки конкретного паттерна используй отдельный раздел
   «Поиск по участкам». Сброс вернёт обычный каталог.

| Difficulty | ID | Что ожидается в v3 |
| --- | ---: | --- |
| [Black Rover — Extreme](https://osu.ppy.sh/beatmapsets/781509#osu/1655981) | 1655981 | Jump около 24.3% покрытия, участок с 1:06.309 |
| [Blue Zenith — ktgster's Extreme](https://osu.ppy.sh/beatmapsets/292301#osu/657917) | 657917 | Stream около 51.8%, длинный участок с 2:57.434 |
| [HONESTY](https://osu.ppy.sh/beatmapsets/905621#osu/2079597) | 2079597 | Stream около 64.2%, jump около 10.1% |
| [C-TYPE — Bonsai's BasS-TYPE](https://osu.ppy.sh/beatmapsets/757146#osu/1620144) | 1620144 | Linear jump около 72%; кандидат с 0:02.654 |
| [UNION!! — Singing!!](https://osu.ppy.sh/beatmapsets/2532902#osu/5600010) | 5600010 | Burst с 3:46.557, jump с 3:47.952 |
| [squall — tempest](https://osu.ppy.sh/beatmapsets/1958773#osu/4058282) | 4058282 | Cutstream у 0:46.041 |
| [Signal — Interference](https://osu.ppy.sh/beatmapsets/1286349#osu/2670866) | 2670866 | Известный пропуск spaced burst у 1:18 |

Проценты и времена относятся к проверенным SHA-256 в
[отчёте](../experiments/2026-12-20-skill-search.md). Доля — число уникальных
переходов внутри кандидатов / число соседних пар объектов карты.
Ранжирование дополнительно учитывает длину и повторяемость участков.
Это экспериментальный показатель выраженности, без калиброванной вероятности.
Смешанные карты могут попадать в несколько выдач.

## Проверка API

```powershell
$r = Invoke-RestMethod 'http://localhost:8000/lab/api/skills/search?skill=stream&limit=10'
$r.rows | ForEach-Object {
  [PSCustomObject]@{
    Title = $_.row.title
    Difficulty = $_.row.version
    CoveragePct = [math]::Round(100 * $_.coverage, 1)
    Score = $_.score
    StartMs = $_.evidence.start_ms
  }
}
$r.covered_maps
$r.catalogue_maps
```

Проверяй, что coverage соответствует участкам, а score упорядочен по убыванию.
Если covered_maps меньше catalogue_maps, импортируй точные исходные .osu повторно.

При ошибке фиксируй ID difficulty, NM, SHA-256, ожидаемый паттерн, временные
границы, факт пропуска или ложного совпадения. Это позволит воспроизвести
проблему. Для проверки ранжирования отмечай выраженный, эпизодический или
отсутствующий навык после просмотра difficulty целиком.
