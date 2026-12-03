# CLAUDE.md

**Аналитик AI** — единая платформа Generative BI и AI Business & Systems Analyst, преобразующая запросы на естественном языке в SQL-запросы, графики, интерактивные HTML-дашборды и проектные артефакты (BRD, SRS, User Stories, Use Cases, OpenAPI 3.0, диаграммы BPMN 2.0 и ERD в формате Draw.io).

## Структура репозитория

- **ui/** — фронтенд на Next.js 14 + бэкенд Apollo GraphQL (TypeScript, Yarn 4.5.3)
- **ai-service/** — сервис AI/LLM-пайплайнов (Python 3.12, FastAPI, LangGraph, NetworkX, Haystack)
- **launcher/** — CLI-утилита развёртывания и конвертации dbt (Go 1.18+, Make)
- **docker/** — конфигурации Docker Compose и Nginx для запуска всего стека
- **deployment/** — манифесты Kubernetes / Kustomize
- **mdl/** — JSON-схема семантического слоя (`mdl.schema.json`)

## Сборка, тесты и проверка типов

### ui (TypeScript / Next.js)

```bash
cd ui
yarn install
yarn dev                # Dev-сервер на порту 3000 (TZ=UTC)
yarn build              # Production-сборка
yarn lint               # Проверка типов TypeScript + ESLint
yarn check-types        # tsc --noEmit
yarn test               # Unit-тесты Jest
yarn migrate            # Миграции БД Knex
```

Переменные окружения UI: `DB_TYPE=sqlite` (или `pg`), `SQL_ENGINE_ENDPOINT`, `AI_SERVICE_ENDPOINT`, `IBIS_SERVER_ENDPOINT`, `DRAWIO_ENDPOINT`.

### ai-service (Python / FastAPI)

```bash
cd ai-service
PYTHONPATH=. .venv/bin/pytest -v tests/pytest/test_analyst_drawio.py tests/pytest/test_analyst_pipeline.py
```

Конфигурация задаётся через `config.yaml` (секции `llm`, `embedder`, `engine`, `document_store`, `pipeline`, `settings`) и переменные окружения.

### launcher (Go)

```bash
cd launcher
make build
make test
```

## Запуск в Docker

```bash
cd docker
cp .env.example .env
cp config.example.yaml config.yaml
docker compose up -d --build
```
