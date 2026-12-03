## Сервисы Docker Compose

- `sql-engine` — семантический SQL-движок выполнения запросов.
- `ibis-server` — сервер коннекторов к источникам данных.
- `ai-service` — сервис AI-пайплайнов (FastAPI, LangGraph, RAG, Text-to-SQL, Draw.io).
- `qdrant` — векторное хранилище для семантического слоя, инструкций и SQL-пар.
- `ui` — веб-интерфейс Аналитик AI (Next.js + Apollo GraphQL).
- `drawio` — встроенный контейнер редактора диаграмм Draw.io.
- `nginx` — единый reverse-proxy для UI, SSE-стриминга и Draw.io.
- `bootstrap` — инициализация конфигурационных файлов и директории `mdl`.

## Быстрый запуск

1. Скопируйте `.env.example` в `.env` и укажите API-ключ выбранного LLM-провайдера (`DEEPSEEK_API_KEY`, `OPENAI_API_KEY` и т.д.).
2. Скопируйте `config.example.yaml` (или `config.ollama.example.yaml`) в `config.yaml` и настройте модель LLM и эмбеддер.
3. Запустите сервисы: `docker compose --env-file .env up -d --build`.
4. Остановка сервисов: `docker compose --env-file .env down`.

### Дополнительно

- Если порт `3000` занят, измените переменную `HOST_PORT` в `.env`.
- После изменения `config.yaml` перезапустите AI-сервис командой:
  `docker compose --env-file .env up -d --force-recreate ai-service`
- Подробное описание настройки провайдеров LLM и эмбеддеров приведено в [ai-service/docs/configuration.md](../ai-service/docs/configuration.md).
