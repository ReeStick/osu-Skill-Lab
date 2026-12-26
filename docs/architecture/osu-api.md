# Импорт и provenance

`POST /analyses` принимает raw .osu (v14 standard), 4 MiB максимум.
Хеши точных bytes сохраняются до освобождения входа. У ID из файла статус claim.
Для каталога нужен official checksum match или отдельный mirror source.
[Хранение](database.md), [batch import](batch-processing.md).

## Official checksum

`POST /analyses/{analysis_id}/verify-osu` использует сохранённый MD5;
повторный исходник не нужен. OAuth client_credentials/public, ID и secret
задаются вместе через OSU_LAB_OSU_CLIENT_ID и OSU_LAB_OSU_CLIENT_SECRET
(.env, секреты не выводить). Timeout 10 s, TTL 3600 s. Настройка OAuth:
[osu! account](https://osu.ppy.sh/home/account/edit#oauth).
GET/list использует сохранённые metadata без сети; explicit refresh после TTL.

Lookup передаёт только checksum, без filename/claimed ID fallback. Проверка
положительных IDs, nested set ID, standard, bounded strings, aware timestamp,
точного MD5. Token только RAM; 401 обновляет token и повторяет GET один раз,
повторный 401/403 — cooldown. Успех 200 с прежним analysis, `identity_status=
checksum_match`, `osu` metadata и claimed_ids_match (true/false/null).
fetched_at и last_updated — разные времена; refresh error сохраняет прежний
cache. MD5 match относится к наблюдению, SHA-256 идентифицирует exact bytes.
File metadata/claims не переписываются; set_creator и difficulty creator
различаются. API response/schema version сохраняются; внешние SR/PP не
подменяют локальные snapshots.

Cache success в БД на TTL (60–86400 s), LRU 256 checksum (issues 60 s).
Два незавершённых verify на процесс, сериализация HTTP 1.05 s, включая OAuth.
429 cooldown Retry-After seconds/date, min 60 s, max 7 суток, default 60 s.
Нет немедленного retry 5xx/timeout и распределённого official limiter.
Фиксированный host, redirects off, proxy env off; decoded response cap OAuth
16 KiB, metadata 512 KiB. Health не обращается к upstream.

Ошибки: 404 analysis_not_found/osu_not_found, 409 checksum mismatch/unavailable,
422 unsupported ruleset, 429 busy/rate_limited, 502 bad_response/unavailable,
503 not_configured/auth_failed/storage_unavailable, 504 timeout.
В error не включать upstream body, токены или exception messages.

## Hinamizawa

`POST /imports/hinamizawa/{beatmap_id}?expected_sha256=...` — synchronous
201 новый versioned analysis / 200 reused. Опциональный pin 64 lowercase hex.
Metadata batch 1–100 IDs, dedup; response partitions results/missing/unresolved
должны точно покрывать запрос. Unresolved retryable, missing — 404.
Отдельный raw GET. Требуется mode osu, metadata MD5; свежий official MD5
при наличии сверяется до download. Без нового official запроса и без
automatic official→mirror fallback. Raw MD5 совпадает с metadata, SHA-256
с pin, parsed file IDs при наличии — с запросом/metadata. UTF-8/BOM standard
v14, HTTP 200 с JSON/empty body отклоняется.

Source observation содержит provider, requested ID, metadata set ID/checksum,
adapter/schema versions, last_updated/fetched_at/file_fetched_at и nullable
source layers/freshness/ETag. Receipt и analysis сохраняются одной
транзакцией. Mirror source не даёт official checksum_match; bytes в RAM.
Preview исходника сверяет SHA-256 прежней редакции перед использованием.
Официальный API и зеркало — разные источники.

Timeout 20 s (≤30), metadata TTL 600 s (60–86400), metadata cap 2 MiB.
Host фиксирован, redirects off, User-Agent osu-skill-lab/0.1.0; official
credentials/cookies не передаются. Metadata cache 256 IDs (issues 60 s),
raw per-ID pacing 60 s, cached result без bytes. 429/503/transport → cooldown
с Retry-After seconds/date; общий PostgreSQL budget 1.05 s для реальных HTTP.
API admission один активный и один ожидающий, прочие 429. Worker capacity
и retry — в [batch contract](batch-processing.md). Синхронный import не
создаёт durable job. Error detail code/message/retryable: 404 missing,
409 checksum mismatch, 422 unsupported input, 429 busy/cooldown,
502 invalid response, 503 unavailable/unresolved, 504 timeout.

Источники: [official API](https://osu.ppy.sh/docs/),
[metadata](https://mirror.hinamizawa.ai/docs/beatmap-info),
[raw .osu](https://mirror.hinamizawa.ai/docs/osu-file),
[limits](https://mirror.hinamizawa.ai/docs/rate-limits).
