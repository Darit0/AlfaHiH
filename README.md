# AI Process Architect

Проект для Hack iN Home 2026 × Альфа-Банк. Сервис загружает бизнес-процесс из JSON, анализирует шаги и рассчитывает KPI для сравнения исходного процесса As-Is и сценария To-Be. Учебные данные синтетические.

## Запуск

Из корня репозитория скопируйте `.env.example` в `.env`, если файл ещё отсутствует, и задайте в нём локальный `POSTGRES_PASSWORD`.

```bash
docker compose up --build -d --wait
```

Compose запускает Backend и PostgreSQL. API доступен через [Swagger UI](http://127.0.0.1:8000/docs). В другом терминале запустите клиент.

```bash
cd frontend
npm ci
npm run dev
```

Откройте [интерфейс](http://127.0.0.1:5173). Из корня репозитория запустите официальный smoke командой `python3 scripts/smoke.py http://127.0.0.1:8000`.

## Репозиторий

- [Backend](backend/README.md) — запуск, конфигурация и smoke-проверка.
- [Frontend](frontend/README.md) — запуск клиента и браузерные тесты.
- [ML](ml/) — Python-провайдеры анализа и чата внутри Backend. [Контракт интеграции](.agents/ml/INTEGRATION.md).
- [Материалы организаторов](datasets/README.md) — описание кейса, схемы, примеры процессов, формулы и критерии приёмки.
- [OpenAPI](.agents/shared/openapi.json), [диаграммы](diagrams/README.md) и [приёмка переноса](.agents/architect/ARCHITECTURE_VERIFICATION.md).
- [AGENTS.md](AGENTS.md) — общие правила работы в репозитории.
