# ---------- builder: собираем виртуальное окружение из pyproject.toml ----------
FROM python:3.12-bookworm AS builder

RUN pip install --no-cache-dir poetry==1.8.3

ENV POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=1 \
    POETRY_VIRTUALENVS_CREATE=1 \
    POETRY_CACHE_DIR=/tmp/poetry_cache

WORKDIR /app

COPY pyproject.toml poetry.lock ./

# lock синхронизируется с pyproject (без обновления уже зафиксированных версий),
# затем ставятся только runtime-зависимости
RUN poetry lock --no-update \
    && poetry install --without dev,eval,test --no-root \
    && rm -rf $POETRY_CACHE_DIR

# ---------- runtime: минимальный образ ----------
FROM python:3.12-slim-bookworm AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends netcat-traditional \
    && rm -rf /var/lib/apt/lists/*

ENV VIRTUAL_ENV=/app/.venv \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv

COPY src src
COPY skills skills
COPY entrypoint.sh /app/entrypoint.sh
COPY pyproject.toml pyproject.toml
RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh

ENTRYPOINT [ "/app/entrypoint.sh" ]
