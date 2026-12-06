# Приёмка структуры и архитектуры

Исторический отчёт о переносе структуры. Для индивидуальной ветки `dev` результаты проверки на срезе `3e35c40` приведены в [README](../../README.md#проверки-ветки-dev).

5 декабря 2026 года, МСК. Базовый срез — `f4b547d`, `main` совпадала с локальной ссылкой `origin/main`. Перед правками рабочее дерево было чистым, `git worktree list` показал одну копию. Запрос к удалённому Git в песочнице не разрешился по DNS, а вне песочницы GitHub потребовал учётные данные. Состояние удалённых веток подтверждено только локальными ссылками. Приёмка проводилась в отдельных проектах Compose с собственными томами PostgreSQL на портах 18162–18164. Действующий демонстрационный стек команды продолжал работать отдельно.

## Структура и ответственность

```text
AGENTS.md, README.md, compose.yaml
.agents/
  architect/                приёмка архитектуры и независимая проверка ML
  backend/                  ТЗ, решения, приёмка и материалы Backend
  frontend/                 ТЗ, контракт чата, дизайн-аудит и приёмка Frontend
  ml/                       ТЗ, интеграция, решения и приёмка ML
  shared/                   общий OpenAPI
backend/
  app/                      HTTP, SSE, БД, KPI, MCP-сервер и реэкспорты
  migrations/
  tests/                    MCP-сервер и общие фикстуры
  ml -> ../ml               совместимость путей Python при локальном запуске
ml/
  analysis/                 оба анализатора
  chat/                     помощник, вызовы MCP, OpenRouter и резервный чат
  tests/                    рекомендации, транспорт модели и интеграция помощника с MCP
frontend/
diagrams/                   C4 L1–L4, ML и ERD, Mermaid и SVG
datasets/                   исходные материалы организаторов
scripts/                    smoke-проверки
```

| Старое место | Новое место | Для кого и зачем |
| --- | --- | --- |
| `backend/app/infrastructure/analysis/{rules,recommendation_engine}.py` | `ml/analysis/` | ML и Backend, два синхронных провайдера с общим `AnalysisRequest` / `AnalysisResult`. |
| `backend/app/infrastructure/chat/{process_assistant,openrouter,rules}.py` | `ml/chat/` | ML и Backend, вызов инструментов модели и резерв. В Backend остаются загрузчик, MCP-сервер, чтение, предпросмотр, подтверждение и транспорт SSE. |
| `backend/tests/{test_openrouter,test_recommendation_engine}.py` | `ml/tests/` | Проверки ML после установки Backend-зависимостей. |
| Три теста помощника внутри `backend/tests/test_mcp_tools.py` | `ml/tests/test_process_assistant.py` | Интеграция помощника с реальным MCP SDK. Три теста собственно MCP-сервера остались в Backend. Общие фикстуры вынесены в `backend/tests/mcp_fixtures.py`. |
| `docs/backend/{AGENTS,START_CODEX,PROGRESS,HANDOFF,RESTRUCTURE}.md` | `.agents/backend/` | Правила и старт для Backend, текущие статусы, передача роли и историческое поручение о предыдущем переносе. Все приходят в свежую копию для возобновления работы. |
| `docs/frontend/{AGENTS,START_CODEX,PROGRESS,FIGMA}.md`, `docs/frontend/ux-audit/START_CODEX.md` | `.agents/frontend/` с прежним вложенным путём для UX/UI | Правила, старт и статусы для Frontend, порядок работы для дизайнера, задания для аудитора. Все приходят в свежую копию. |
| `docs/ml/{AGENTS,START_CODEX,PROGRESS}.md` | `.agents/ml/` | Правила, старт и статусы для ML, доступны в свежей копии. |
| `docs/PROGRESS.md` | Ссылка в корневом [AGENTS.md](../../AGENTS.md) | Устаревший указатель дублировал вход в журнал Backend. |

ТЗ, согласованные решения, стыки и доказательства приёмки находятся в каталогах ролей `.agents/`. Общий снимок API хранится в `.agents/shared/openapi.json`. В `.agents/` по умолчанию игнорируются личные заметки. Исключения по именам для перечисленных командных файлов позволяют доставлять их через Git. Каталоги и документация зависимостей исключались при инвентаризации `SKILL.md`. Проектных `SKILL.md` в отслеживаемом дереве и существующих каталогах ролей не было. Ролевые инструкции доступны через ссылки из корневого `AGENTS.md`.

Модули в `ml/` загружаются Python-провайдерами в процессе Backend. Сборка Docker из корня копирует пакеты `ml/analysis` и `ml/chat` в образ. Для локального запуска через `--app-dir backend` включение пакета обеспечивает относительная ссылка `backend/ml`. [Команды запуска](../../backend/README.md).

## Docker, миграции и OpenAPI

Основные команды выполнялись из корня. Composition использовала локальный Docker Engine 29.10.1 и временно доступный плагин Compose 5.8.1. Для проверок установлены отдельные имена проектов и порты.

| Команда | Ожидание | Факт | Статус | Доказательство |
| --- | --- | --- | --- | --- |
| `docker compose -p alfahih-architect up --build -d --wait` | Образ включает корневые ML-пакеты, Backend и DB готовы | Оба сервиса healthy, PostgreSQL 17.12 | PASS | [Лог запуска](evidence/runtime.log) |
| `docker compose exec -T backend alembic current`, `alembic check`, `pip check` | Head соответствует модели и зависимости разрешены | `0001_p0 (head)`, миграционный diff пуст, сломанных зависимостей нет | PASS | [Лог проверок](evidence/runtime.log) |
| `GET /openapi.json` и сравнение JSON с `.agents/shared/openapi.json` | Полное равенство | 13 путей, JSON идентичен | PASS | [Лог проверок](evidence/runtime.log) |

## Анализ и совместимость

| Команда | Ожидание | Факт | Статус | Доказательство |
| --- | --- | --- | --- | --- |
| `python3 scripts/smoke.py http://127.0.0.1:18162` на исходном образе | База для сравнения | P01–P16 технически, E2E и SYNTHETIC прошли | PASS | [До переноса](evidence/alfahih-architect-baseline-smoke.log) |
| `python3 scripts/smoke.py http://127.0.0.1:18163` с `ml.analysis.recommendation_engine:analyze` | Официальные сценарии, доменные ограничения и KPI работают в новом режиме | P01–P16 технически, E2E и SYNTHETIC прошли. Smoke оставляет экспертную оценку P09/P10/P14/P15 за рамками числовой приёмки | PASS | [Новый анализатор](evidence/alfahih-architect-engine-smoke.log) |
| `python3 scripts/smoke.py http://127.0.0.1:18164` с `app.ml:analyze`, `python3 scripts/chat_smoke.py http://127.0.0.1:18164` с `app.infrastructure.chat.rules:chat` | Старые значения загружаются, REST и текстовый SSE совместимы | Технический P01–P16, E2E, SYNTHETIC и чат прошли. Проверены контекст As-Is, ошибки и сохранность данных | PASS | [Smoke](evidence/alfahih-architect-legacy-smoke.log), [SSE](evidence/legacy-chat.log) |
| `python3 scripts/recommendation_review_smoke.py http://127.0.0.1:18163`, повтор на исходном образе с новым анализатором на 18162 | Обоснованные рекомендации на пяти независимых входах | Четыре из пяти на обоих образах. OCR предложен для структурированных заявок без сканов. Совпали технологии, KPI и исход ошибки | FAIL на одном входе, дефект исходной версии | [Сравнение до и после](evidence/independent.log) |
| `PYTHONPATH=backend python -m unittest discover -s backend/tests -v` и `PYTHONPATH=backend python -m unittest discover -s ml/tests -v` | Имена модулей разрешаются и переехавшие проверки проходят | 3 Backend + 20 ML, включая вызов реального MCP SDK с управляемым транспортом модели | PASS | [Лог тестов](evidence/unittest.log) |
| `alembic -c backend/alembic.ini upgrade head`, `uvicorn --app-dir backend app.main:app`, официальный smoke и импорт всех прежних провайдеров | Прежний запуск и загрузка каждого существующего значения срабатывают на чистом дереве | В копии с файлами, попадающими в Git, прошли миграции, импорт и smoke на живой PostgreSQL. Команды выполнялись внутри контейнера с установленными зависимостями Backend | PASS | [Лог чистой копии](evidence/legacy-checkout.log) |

## Chromium, MCP и сохранение

| Команда или действие | Ожидание | Факт | Статус | Доказательство |
| --- | --- | --- | --- | --- |
| `npm run build`, `npm run test:transport`, `API_PROXY_TARGET=http://127.0.0.1:18164 PLAYWRIGHT_PORT=15184 npm run test:e2e` | Сборка и браузерная регрессия со старыми провайдерами | Сборка успешна. 8 транспортных тестов и 10 Chromium-тестов прошли. Один сценарий карточки пропущен по условию текстового режима | PASS | [Лог Frontend](evidence/frontend.log) |
| Vite на 15183, Chromium → импорт JSON и вопрос без ключа OpenRouter | HTTP 201, ответ правил о текущем процессе через token/done | Импорт создан, чат показал резерв, 18 минут As-Is, карточки нет | PASS | [Импорт](evidence/import.png), [Лог](evidence/browser.log) |
| Chromium → анализ синтетического процесса → сохранённый To-Be → запрос правки c допущением при разрешённом UUID | Живая модель вызывает MCP и возвращает карточку, отклонение сохраняет сценарий | Реальная модель выдала карточку 8 → 15 мин, прогноз цикла 39 мин. Отклонение оставило To-Be прежним. При последующем повторе внешний сервис сообщил о лимите | PASS до отклонения, подтверждение с живой моделью BLOCKED лимитом | [Карточка OpenRouter](evidence/live-openrouter-preview.png), [Лог](evidence/browser.log) |
| Chromium → тот же поток с тестовым ответом на границе HTTP OpenRouter → отклонение → второе предложение → «Применить» | Реальные MCP, SSE и транзакция PostgreSQL, UI показывает KPI из ответа подтверждения | `get_step` и два `preview_step_update` прошли по MCP. До подтверждения и после отклонения GET совпал с исходным To-Be. Подтверждение вернуло HTTP 200 и тот же `comparison`, что карточка. GET и UI совпали, To-Be 15/24/39 мин, As-Is прежний | PASS | [До](evidence/controlled-preview.png), [После](evidence/controlled-confirmed.png), [Лог](evidence/browser.log) |

## Архитектурные схемы и ERD

| Команда или действие | Ожидание | Факт | Статус | Доказательство |
| --- | --- | --- | --- | --- |
| `mmdc -i <source.mmd> -o <render.svg> -b white`, Chromium открывает каждый SVG | Исходники редактируемы, рендеры открываются, подписи видны | Открыты и осмотрены 9 SVG. Повторно сняты три существующие копии PNG. C4 L4 состоит из двух потоков кода | PASS | [Каталог схем](../../diagrams/README.md), [Размеры и подписи](evidence/diagrams.log) |
| Сопоставление `models.py`, миграции `0001_p0` и запросов `psql` к `pg_indexes`, `pg_constraint` | Связи, nullable и проверки совпадают с развёрнутой БД | Три прикладные таблицы, внешние ключи и их действия, индексы и CHECK отражены в ERD. Карточка предложения находится в памяти Backend | PASS | [ERD](../../diagrams/erd.svg), [Миграция](../../backend/migrations/versions/0001_p0.py), [Лог PostgreSQL](evidence/erd.log) |

## Известные дефекты и ограничения

- **До переноса.** Recommendation Engine выбирает `ocr_llm_human_review` для шага `document_analysis`, даже если описание прямо сообщает об отсутствии сканов. Случай воспроизведён на `f4b547d` и на обновлённом образе, правило осталось в зоне ML. [Два прогона](evidence/independent.log).
- **Проверка резерва.** Скрипт `chat_smoke.py` содержит проверку отсутствия строки «To-Be» в одном ответе. Ассистент в резервном режиме дописывает ссылку на редактор To-Be даже к ответу об As-Is, поэтому для режима правил проверяли контракт штатным скриптом, для явного резерва — отдельным браузерным проходом.
- **Сторонние сервисы.** После успешной живой карточки повторный проход упёрся в лимит OpenRouter. В изолированной повторной проверке заменялся только ответ внешнего HTTP-транспорта. Рабочие миграции, OpenAPI и данные команды не менялись.

## Итоговая сверка рабочей копии

| Команда | Ожидание | Факт | Статус | Доказательство |
| --- | --- | --- | --- | --- |
| `git diff --check`, проверка локальных Markdown-ссылок и снимок файлов из `git ls-files --cached --others --exclude-standard` | Ссылки разрешаются, командные инструкции попадают в чистую копию, локальные заметки игнорируются | Ссылки и файлы доступны. В чистой копии также разрешается `backend/ml`. В `datasets/`, OpenAPI, коде Frontend и `compose.yaml` diff пуст | PASS | [Лог старого запуска из чистой копии](evidence/legacy-checkout.log) |
| Проверка переноса транспортного импорта `app.infrastructure.chat.openrouter.answer_openrouter` | Старый импорт указывает на ту же функцию, что `ml.chat.openrouter.answer_openrouter` | Некорректный промежуточный реэкспорт исправлен. Повтор на чистой копии прошёл | PASS | [Лог загрузки провайдеров](evidence/legacy-checkout.log) |
