# AI Process Architect

Проект для Hack iN Home 2026 × Альфа-Банк. Сервис загружает бизнес-процесс из JSON, анализирует шаги и рассчитывает KPI для сравнения исходного процесса As-Is и сценария To-Be. Учебные данные синтетические.

## Запуск

Из корня репозитория скопируйте `.env.example` в `.env`, если файл ещё отсутствует, и задайте в нём локальный `POSTGRES_PASSWORD`.

```bash
docker compose up --build -d --wait
```

Compose запускает Backend и PostgreSQL. API доступен через [Swagger UI](http://127.0.0.1:8000/docs). Для Frontend выделен каталог [frontend/](frontend/), интерфейс пока в разработке.

## Репозиторий

- [Backend](backend/README.md) — запуск, конфигурация и smoke-проверка.
- [Материалы организаторов](datasets/README.md) — схемы, примеры процессов, формулы и критерии приёмки.
- [OpenAPI](docs/openapi.json) и [диаграммы](diagrams/) — контракт и архитектура проекта.
- [AGENTS.md](AGENTS.md) — общие правила работы в репозитории.
