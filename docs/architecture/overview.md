# Архитектура

Модульный монолит Python/FastAPI и PostgreSQL. `analysis` содержит независимые
алгоритмы, `application` готовит versioned результаты, `infrastructure`
работает с БД и внешними источниками, `api` — HTTP и статический /lab.
Worker выполняет CPU-анализ и durable batch import через RabbitMQ.
Данные .osu обрабатываются временно, в PostgreSQL остаются fingerprint,
метаданные и скалярные результаты.

Актуальные контракты перечислены в [README](../../README.md).
