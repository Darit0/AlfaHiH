# AI Process Architect · Frontend

Из корня репозитория запустите Backend и PostgreSQL по [инструкции Backend](../backend/README.md).

```bash
cd frontend
npm ci
npm run dev
```

Откройте [клиент на 5173](http://127.0.0.1:5173). Vite передаёт запросы `/api/v1` на `http://127.0.0.1:8000`. Для другого локального адреса задайте `API_PROXY_TARGET`. При сборке для размещения отдельно от API задайте `VITE_API_BASE_URL` с префиксом `/api/v1` и настройте разрешённый origin на Backend. Переменные `VITE_*` попадают в клиентский код.

```bash
npm run build
npx playwright install chromium
npm run test:e2e
```

Playwright запускает Vite и отправляет реальные HTTP-запросы к запущенному Backend. Тесты создают учебные записи. Снимки и трассировки сохраняются локально в `test-results/`. Публичные критерии и текущий статус приёмки описаны в [журнале проверок](../.agents/frontend/VERIFICATION.md).

`npm run test:transport` запускает отдельные проверки REST/SSE с синтетическими ответами. Для них достаточно Node, Backend и браузер не требуются.
