# Backend

Требуется Docker с Compose v2 либо Python 3.12 и отдельная PostgreSQL. Все команды ниже выполняются из корня репозитория.

```bash
test -e .env || cp .env.example .env
# Задайте локальный POSTGRES_PASSWORD в .env
docker compose up --build -d --wait
docker compose logs backend
python3 scripts/smoke.py http://127.0.0.1:8000
```

[Swagger UI](http://127.0.0.1:8000/docs) · [OpenAPI](http://127.0.0.1:8000/openapi.json) · API /api/v1.
Compose запускает PostgreSQL и backend. Отдельный frontend подключается через `CORS_ORIGINS` (по умолчанию порт 5173).

Для запуска с существующей PostgreSQL установите `DATABASE_URL` с драйвером `postgresql+psycopg` или переменные `POSTGRES_*`.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements.txt
alembic -c backend/alembic.ini upgrade head
alembic -c backend/alembic.ini check
uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000
```

Запускайте один worker для восстановления статусов фоновых задач при старте. По умолчанию используется анализ на правилах. Сменный Python-модуль задаётся через `ANALYSIS_PROVIDER=module:callable`, лимит ожидания через `ANALYSIS_TIMEOUT_SECONDS` (60 секунд).

## Опциональные ML-провайдеры

Без дополнительной настройки работают текущие провайдеры на правилах. Для нового анализа и MCP-чата укажите в локальном `.env`:

```dotenv
ANALYSIS_PROVIDER=ml.analysis.recommendation_engine:analyze
CHAT_PROVIDER=ml.chat.process_assistant:chat
OPENROUTER_ALLOWED_PROCESS_IDS=<внутренние UUID разрешённых учебных процессов через запятую>
```

Оба режима чата локально отвечают на вопросы о KPI и шагах и готовят предпросмотр явной правки активного времени. Для качественных советов расширенного чата установите `OPENROUTER_API_KEY` локально и добавьте UUID процесса в список. Если внешний сервис недоступен, чат переходит в режим правил. Применение настройки — `docker compose up --build -d --wait`. Для карточек чата используйте один worker. [Контракт и примеры](../.agents/ml/INTEGRATION.md).

Символическая ссылка `backend/ml` на корневой пакет `ml/` поддерживает старые способы запуска, включая `uvicorn --app-dir backend` и `PYTHONPATH=backend`. Docker копирует модули из корневого `ml/` в образ. Для существующих конфигураций по-прежнему действуют `app.ml:analyze`, `app.infrastructure.analysis.rules:analyze`, `app.infrastructure.analysis.recommendation_engine:analyze`, `app.infrastructure.chat.rules:chat` и `app.infrastructure.chat.process_assistant:chat`.

Из корня репозитория после установки зависимостей Backend:

```bash
PYTHONPATH=backend python -m unittest discover -s backend/tests -v
PYTHONPATH=backend python -m unittest discover -s ml/tests -v
python3 scripts/recommendation_review_smoke.py http://127.0.0.1:8000
```

Независимый smoke рекомендаций запускайте с `ml.analysis.recommendation_engine:analyze` на отдельной учебной БД.
