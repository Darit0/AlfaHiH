# Архитектурные схемы

| Схема | Редактируемый исходник | Рендер |
| --- | --- | --- |
| C4 L1 · системный контекст | [Mermaid](c4-context.mmd) | [SVG](c4-context.svg) |
| C4 L2 · контейнеры | [Mermaid](c4-containers.mmd) | [SVG](c4-containers.svg) |
| C4 L3 · компоненты Backend | [Mermaid](c4-backend-components.mmd) | [SVG](c4-backend-components.svg) |
| C4 L4 · код рекомендаций | [Mermaid](c4-code-recommendations.mmd) | [SVG](c4-code-recommendations.svg) |
| C4 L4 · код чата и подтверждения | [Mermaid](c4-code-chat.mmd) | [SVG](c4-code-chat.svg) |
| ERD · прикладные таблицы | [Mermaid](erd.mmd) | [SVG](erd.svg) |
| ML · диагностика и рекомендации | [Mermaid](ml-recommendations.mmd) | [SVG](ml-recommendations.svg) |
| ML · контекст помощника | [Mermaid](ml-assistant-context.mmd) | [SVG](ml-assistant-context.svg) |
| ML · жизненный цикл предложения | [Mermaid](ml-chat-proposal.mmd) | [SVG](ml-chat-proposal.svg) |

Compose поднимает Backend и PostgreSQL. Frontend запускается через Vite, React исполняется в браузере. ML-провайдеры и транспорт MCP SDK работают внутри процесса Backend. Во внешний OpenRouter уходит только разрешённый хостом контекст опционального чат-провайдера. SSE передаётся по HTTP.

ERD описывает прикладные таблицы из [ORM](../backend/app/infrastructure/persistence/models.py) и [миграции](../backend/migrations/versions/0001_p0.py). Alembic отдельно ведёт служебную таблицу версий. Краткоживущие карточки чата хранятся в памяти одного worker.

Из корня репозитория после установки Mermaid CLI:

```bash
for source in diagrams/*.mmd; do
  mmdc -i "$source" -o "${source%.mmd}.svg" -b white
done
```
