# AGENTS.md — общие правила AI Process Architect

Общайся по-русски, код пиши на английском. Стоп-код 06.12.2026 11:00 по Москве. Приоритет — демонстрируемый P0, затем согласованные P1/P2. Сверяй задачи с официальными схемами, формулами и критериями в `datasets/`. Сохраняй исходные материалы и используй эталонные метрики только для тестов.

Перед изменениями проверь Git, текущий код и журналы своей роли. Уважай границы работы коллег. Существенные изменения контрактов, архитектуры, KPI, приоритетов и ответственности согласуй. Различай запланированное, реализованное и фактически проверенное. Секреты храни локально. Разрушительные операции Git и публикация в общую ветку требуют разрешения.

- Код и миграции Backend находятся в [backend/](backend/), код Frontend — в [frontend/](frontend/), провайдеры анализа и чата — в [ml/](ml/). Общий запуск выполняется из корня по [README](README.md) и [compose.yaml](compose.yaml).
- Backend использует [стартовый промпт](.agents/backend/START_CODEX.md), [ролевые правила](.agents/backend/AGENTS.md) и [ТЗ v1.4](.agents/backend/BACKEND_SPEC.md). При продолжении работы сверяй состояние с [журналом прогресса](.agents/backend/PROGRESS.md) и [результатами проверок](.agents/backend/VERIFICATION.md).
- Frontend использует [стартовый промпт](.agents/frontend/START_CODEX.md), [ролевые правила](.agents/frontend/AGENTS.md) и [ТЗ](.agents/frontend/FRONTEND_SPEC.md).
- ML использует [стартовый промпт](.agents/ml/START_CODEX.md), [ролевые правила](.agents/ml/AGENTS.md), [ТЗ](.agents/ml/ML_SPEC.md) и [контракт интеграции](.agents/ml/INTEGRATION.md).
- Общие точки интеграции — [OpenAPI](.agents/shared/openapi.json), Python-типы в [backend/app/schemas.py](backend/app/schemas.py) (импорт `app.schemas`) и материалы в `diagrams/`.
- Официальное [описание кейса](datasets/organizer-case.pdf) и сопутствующие [материалы организаторов](datasets/README.md) находятся в `datasets/`.
- ТЗ, контракты и приёмка находятся в [.agents/](.agents/), в каталогах ролей и общем `shared/`. Командные материалы в `.agents/` приходят со свежим клоном по исключениям из [.gitignore](.gitignore). Локальные заметки ролей игнорируются.
- Архитектор использует [поручения по приёмке ML](.agents/architect/ML_REVIEW_HANDOFF.md) и [результаты приёмки структуры](.agents/architect/ARCHITECTURE_VERIFICATION.md).
