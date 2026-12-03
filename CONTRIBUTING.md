# Участие в разработке Аналитик AI

## Структура проекта

- `ui/` — веб-интерфейс (Next.js 14, TypeScript, Apollo GraphQL, Knex).
- `ai-service/` — сервис AI-пайплайнов (Python 3.12, FastAPI, LangGraph, Haystack, Qdrant).
- `launcher/` — CLI-утилита (Go).
- `mdl/` — JSON-схема семантического слоя.
- `docker/`, `deployment/` — Docker Compose / Nginx и манифесты Kubernetes.

## Как внести изменения

1. Создайте ветку от `main`.
2. Внесите изменения и прогоните тесты:
   - UI: `cd ui && yarn lint && yarn test`
   - AI Service: `cd ai-service && PYTHONPATH=. .venv/bin/pytest -v tests/pytest`
   - Launcher: `cd launcher && make test`
3. Используйте Conventional Commits: `type(scope): описание`, где scope — `ui`, `ai-service`, `launcher`, `docker`.
4. Откройте Pull Request в [репозитории проекта](https://github.com/EugeneZZF/analAi).

## Локальный запуск всего стека

```bash
cd docker
cp .env.example .env
cp config.example.yaml config.yaml
docker compose up -d --build
```

Для разработки отдельного сервиса используйте `docker/docker-compose-dev.yaml` и запускайте нужный сервис из исходников.
