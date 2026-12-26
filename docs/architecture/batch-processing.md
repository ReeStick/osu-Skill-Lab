# Durable batch и worker

PostgreSQL jobs/outbox/leases, RabbitMQ `osu.analysis-items.v1`, отдельные
dispatcher и worker. Один элемент = одна карта. Источник — Hinamizawa;
[контракт импорта](osu-api.md). Сервисы и параметры в compose.yaml/config.py.

## API

```powershell
$key = [guid]::NewGuid().ToString()
$body = @{provider='hinamizawa'; items=@(@{beatmap_id=1960574}, @{beatmap_id=658127})} | ConvertTo-Json -Depth 4
$batch = Invoke-RestMethod -Method Post http://localhost:8000/analysis-batches -ContentType application/json -Headers @{'Idempotency-Key'=$key} -Body $body
Invoke-RestMethod "http://localhost:8000/analysis-batches/$($batch.id)"
Invoke-RestMethod -Method Post "http://localhost:8000/analysis-batches/$($batch.id)/cancel"
```

POST 202 после commit, Location и snapshot; UUID key обязателен.
Повтор key+request возвращает текущий batch; конфликт request — 409.
До 100 entries, dedup ID/pin с сохранением порядка, конфликт pins — 422.
Опциональный expected_sha256 — 64 lowercase hex; URL/set ID не принимаются.
Admission 1000 unfinished jobs под advisory transaction lock, 429 Retry-After 5.
GET без внешней сети. Неизвестный batch — 404, ошибка БД — 503.

Item: queued → running → succeeded/failed/retry_wait; retry_wait → running.
Cancel unfinished → cancelled. Batch: pending/running, completed,
completed_with_errors, failed, cancelled. Job хранит attempts, expected/
observed SHA-256, retry, lease, analysis_id, последний error code/message.

## Выполнение и восстановление

Acceptance записывает batch/jobs; dispatcher публикует persistent notification
(version=1,item_id) и восстанавливает expired leases; worker claim → metadata →
raw GET → pin SHA-256 → CPU → commit result/source → commit item → ACK.
Confirm+DB failure и crash после result commit допускают повтор.
Старый lease не может сохранять pin/result/error после cancel/expiry.
Пять попыток; lease 90 s, heartbeat 15 s, delivery retry 30 s, poll 1 s.
AMQP publish/connect 5 s, reconnect pause 5 s; durable queue, 2000 ready,
overflow reject-publish. Retry respecting Retry-After/exponential до 300 s;
missing/404, unsupported format/mode/encoding, checksum/ID conflict постоянны,
unresolved retryable. Несовместимая pipeline identity — pipeline_version_mismatch.

4 MiB raw bytes только RAM, перед CPU observed SHA-256 становится pin retry.
После crash полный GET, 304 без bytes недостаточен. Нет disk staging.
Cancel останавливает ожидание/download; начатый CPU может завершить result,
но cancelled item не станет succeeded. Фатальный сбой CPU pool сохраняет
retry, отменяет соседей, worker exit 1; Compose restart создаёт новый pool.
Ранее сохранённые results остаются доступны.

## Capacity

`OSU_LAB_WORKER_CONCURRENCY=1..32` (default 1), CLI worker --concurrency N
выше env; изменение после restart. N = prefetch, application/import slots,
ProcessPoolExecutor max_workers. Slot берётся до чтения message; ACK
после своего сохранённого перехода. Невалидный message отклоняется.
При shutdown pool дожидается CPU, незавершённые доставки возвращаются broker.
Per-ID gate/lock допускает параллельный CPU разных карт; повтор CPU на другом
worker защищён unique constraints. HTTP client сериализует сетевые операции.
Shared PostgreSQL Hinamizawa budget (pacing 1.05 s, monotonic cooldown)
учитывает только реальные HTTP запросы, включая API и workers.
Несколько workers могут подключаться к одной DB/queue с разным N.
Capacity не входит в identity расчёта. API capacity отдельно: один
активный импорт и один ожидающий. Порты локального Compose loopback.

```powershell
docker compose up -d --build --wait api dispatcher worker
uv run --locked python -m osu_skill_lab.workers dispatcher
uv run --locked python -m osu_skill_lab.workers worker --concurrency 4
```

API health/ready проверяет БД, не broker/upstream. Delivery tests требуют
OSU_LAB_TEST_RABBITMQ_URL и test DB. Никаких новых очередей без сценария.
