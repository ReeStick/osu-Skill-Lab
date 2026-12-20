# Проверка

```powershell
uv run --locked pytest
node --test tests/web/*.test.mjs
```

Интеграционные тесты требуют PostgreSQL `OSU_LAB_TEST_DATABASE_URL` с
суффиксом _test; схема создаётся и удаляется тестом. RabbitMQ delivery
тесты требуют OSU_LAB_TEST_RABBITMQ_URL. Для тестов geometry укажите
OSU_REFERENCE_DLL. [Сборка reference](reference/README.md).

Browser smoke (Playwright установлен в отдельном node_modules, NODE_PATH
указывает туда):

```powershell
node tests/web/catalogue-browser.cjs
```

Проверка с живым сервисом описана в [README](../README.md).

`unlabeled_osu_maps/` — пользовательские локальные .osz, не размеченный корпус.
`osu-skill-lab extract-osz tests/unlabeled_osu_maps` извлекает .osu в
игнорируемый data/unpacked_osu_maps. Не удалять или коммитить карты.
`fixtures/analytic-v14.osu` — синтетический fixture. Контрольные примеры
`tests.reference.skill_controls` проверяют все восемь типов с pinned reference.
