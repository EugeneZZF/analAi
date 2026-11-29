# Архитектура проекта Аналитик AI и сервиса `wren-ai-service`

## 1. Что это за проект

**Аналитик AI** — это единая **GenBI (Generative BI)** и **AI Business & Systems Analyst** платформа, которая позволяет задавать вопросы к базам данных на естественном языке и получать точный SQL, графики (Vega-Lite), HTML-дашборды, текстовые аналитические выводы, а также проектные артефакты (BRD, SRS, User Stories, Use Cases, OpenAPI) и интерактивные диаграммы Draw.io (BPMN, ERD).

Ключевая идея проекта — **семантический слой (MDL — Modeling Definition Language)**. Вместо передачи LLM «сырого» DDL таблиц (где модель может перепутать бизнес-термины, джойны и фильтры), семантический слой заранее описывает модели, связи, метрики и вычисляемые поля. Запросы пользователя проходят через цепочку RAG-поиска и LLM-пайплайнов, опирающихся на MDL.

### Структура монорепозитория

- `wren-ui` — веб-интерфейс на Next.js / TypeScript и GraphQL (Apollo), через который пользователь работает с моделями данных, дашбордами и чатом.
- `wren-ai-service` — Python-сервис на базе FastAPI (порт по умолчанию `5556`), отвечающий за RAG, оркестрацию LLM-пайплайнов, генерацию SQL, графиков, рекомендаций и ответов.
- `wren-engine` — семантический движок выполнения SQL-запросов поверх подключённых источников данных (PostgreSQL, BigQuery, Snowflake, DuckDB, ClickHouse и др.).
- `wren-mdl` — JSON-схема (`mdl.schema.json`) для описания семантических моделей.
- `wren-launcher` — CLI-утилита на Go для локального запуска стека.
- `deployment` / `docker` — манифесты Kubernetes (Kustomize) и Docker Compose.

> Визуальная UML-диаграмма классов сервиса `wren-ai-service/src` находится в файле [class-diagram.drawio](file:///Users/miroslav/Desktop/analAi/class-diagram.drawio) (разбита на 4 вкладки: *High-Level Architecture*, *Services Layer*, *Core & Providers*, *Pipelines*).

---

## 2. Общая слоистая архитектура `wren-ai-service`

Точка входа сервиса — [wren-ai-service/src/__main__.py](file:///Users/miroslav/Desktop/analAi/wren-ai-service/src/__main__.py). При запуске FastAPI-приложения (`lifespan`):
1. Загружаются настройки (`Settings` из [config.py](file:///Users/miroslav/Desktop/analAi/wren-ai-service/src/config.py) и `config.yaml`).
2. Инициализируются компоненты провайдеров и пайплайнов (`generate_components(settings.components)`).
3. Собирается DI-контейнер `ServiceContainer` и метаданные `ServiceMetadata` ([globals.py](file:///Users/miroslav/Desktop/analAi/wren-ai-service/src/globals.py)).
4. Подключается трассировка Langfuse (`init_langfuse`) и роутеры API `/v1` (`src/web/v1/routers`).

Архитектура разделена на 4 основных слоя:

```text
Web API (/v1 routers)
   └──► Services Layer (ServiceContainer, 14 бизнес-сервисов, DTO)
           └──► Pipelines Layer (Generation, Indexing, Retrieval)
                   └──► Core Layer (BasicPipeline, PipelineComponent, абстракции)
                           └──► Providers & Engines Layer (LiteLLM, FastEmbed, Qdrant, WrenEngine)
```

---

## 3. Подробное описание слоёв

### 3.1. Web & Services Layer (`wren-ai-service/src/web/v1/` и `globals.py`)

Слой принимает HTTP-запросы через FastAPI-роутеры (`web/v1/routers/`), управляет асинхронным выполнением задач, кэшированием результатов, стримингом (SSE) и передаёт управление в пайплайны.

- **`ServiceContainer`** (`globals.py`) — единый контейнер зависимостей, хранящий экземпляры всех 14 сервисов.
- **Базовые модели и контракты** (`web/v1/services/__init__.py`):
  - `BaseRequest` — базовый Pydantic-класс запросов (`project_id`, `thread_id`, `configurations`, `request_from`).
  - `Configuration` — языковые настройки и часовой пояс (`language`, `timezone`).
  - `MetadataTraceable` — примесь для прикрепления метаданных и ошибок к трассировке.
  - `SSEEvent` — сериализация событий для Server-Sent Events.
- **Управление навыками (Skills)** (`web/v1/services/skills.py`):
  - `SkillsService` и `SkillDocument` — загрузка, хранение, сопоставление (`match_skills`) и форматирование пользовательских/встроенных инструкций и триггеров.
- **Бизнес-сервисы**:
  - **Вопросы и генерация SQL**:
    - `AskService` — полный цикл ответа на вопрос (`ask`, `stop_ask`, `get_ask_result`, `get_ask_streaming_result`): классификация намерения, поиск схемы, планирование, генерация и самокоррекция SQL.
    - `AskFeedbackService` — доработка/перегенерация SQL по обратной связи пользователя.
    - `SqlCorrectionService` — исправление невалидного SQL по тексту ошибки (`correct`).
    - `SqlAnswerService` — генерация текстового ответа на естественном языке по результатам SQL-запроса (с поддержкой стриминга).
    - `SqlQuestionService` — обратная задача: генерация вопроса на естественном языке по готовому SQL.
  - **Визуализация**:
    - `ChartService` — генерация спецификации графика по вопросу, SQL и данным.
    - `ChartAdjustmentService` — изменение типа графика, осей и группировок по запросу пользователя.
  - **Индексация и семантика**:
    - `SemanticsPreparationService` — асинхронная индексация MDL-схемы в векторное хранилище и удаление семантики проекта.
    - `SqlPairsService` — индексация и удаление эталонных пар «вопрос ↔ SQL».
    - `InstructionsService` — индексация и удаление пользовательских инструкций.
  - **Рекомендации и описания**:
    - `QuestionRecommendation` — генерация рекомендуемых вопросов по схеме БД.
    - `RelationshipRecommendation` — автоматический поиск связей между моделями данных.
    - `SemanticsDescription` — генерация текстовых описаний для таблиц и колонок MDL.

---

### 3.2. Core Layer (`wren-ai-service/src/core/`)

Слой задаёт контракты и базовые строительные блоки, отвязывая бизнес-логику пайплайнов от конкретных LLM, эмбеддеров, векторных БД и SQL-движков.

- **`BasicPipeline`** (`core/pipeline.py`) — базовый класс для всех пайплайнов; инкапсулирует Haystack-пайплайн (`_pipe`) и предоставляет единый метод `run()`.
- **`PipelineComponent`** (`core/pipeline.py`, реализует `Mapping`) — контейнер зависимостей, передаваемый в пайплайны; объединяет `llm_provider`, `embedder_provider`, `document_store_provider` и `engine`.
- **Абстрактные провайдеры** (`core/provider.py`):
  - `LLMProvider` — интерфейс генератора текста (`get_generator()`, `get_model()`, `get_model_kwargs()`, `get_context_window_size()`).
  - `EmbedderProvider` — интерфейс моделей эмбеддингов для текста и документов (`get_text_embedder()`, `get_document_embedder()`, `get_model()`).
  - `DocumentStoreProvider` — интерфейс векторного хранилища и ретривера (`get_store()`, `get_retriever()`).
- **Абстракция SQL-движка** (`core/engine.py`):
  - `Engine` — базовый класс с методом `execute_sql(sql, session, dry_run)`.
  - `EngineConfig` — Pydantic-конфигурация движка (`provider`, `config`).

---

### 3.3. Pipelines Layer (`wren-ai-service/src/pipelines/`)

Все классы этого слоя наследуются от `BasicPipeline` и разделены на три подслоя:

#### A. Indexing Pipelines (`pipelines/indexing/`)
Отвечают за подготовку, разбиение на чанки (chunking) и запись знаний в векторное хранилище (Qdrant):
- `DBSchema` — индексация DDL моделей, связей, представлений и метрик (использует `DDLChunker`).
- `HistoricalQuestion` — индексация представлений/исторических вопросов (использует `ViewChunker`).
- `TableDescription` — индексация описаний таблиц (использует `TableDescriptionChunker`).
- `Instructions` — индексация пользовательских правил (`InstructionsConverter`, `InstructionsCleaner`).
- `SqlPairs` — индексация пар «вопрос–SQL» (`SqlPairsConverter`, `SqlPairsCleaner`).
- `ProjectMeta` — сохранение метаданных проекта.
- Вспомогательные классы: `DocumentCleaner`, `MDLValidator`, `AsyncDocumentWriter`.

#### B. Retrieval Pipelines (`pipelines/retrieval/`)
Отвечают за поиск релевантного контекста (RAG) и получение метаданных перед генерацией:
- `DbSchemaRetrieval` — поиск релевантных таблиц и отбор колонок (pruning).
- `HistoricalQuestionRetrieval` — поиск похожих исторических вопросов.
- `Instructions` — поиск инструкций с фильтрацией по области (`ScopeFilter`).
- `SqlPairsRetrieval` — поиск похожих примеров SQL-пар.
- `SQLExecutor` — выполнение SQL-запросов через `DataFetcher` и `Engine`.
- `SqlFunctions` — получение списка доступных SQL-функций источника данных (`SqlFunction`).
- `SqlKnowledges` — получение правил диалекта и инструкций SQL (`SqlKnowledge`).
- `PreprocessSqlData` — предобработка табличных данных перед передачей в LLM.

#### C. Generation Pipelines (`pipelines/generation/`)
Отвечают за все задачи генерации с помощью LLM:
- `IntentClassification` — классификация запроса (`TEXT_TO_SQL`, `GENERAL`, `MISLEADING_QUERY`, `USER_GUIDE`) и перефразирование вопроса.
- `SQLGenerationReasoning` / `FollowUpSQLGenerationReasoning` — пошаговое рассуждение (chain-of-thought) со стримингом перед генерацией SQL.
- `SQLGeneration` / `FollowUpSQLGeneration` — генерация SQL-запроса с пост-обработкой и dry-run проверкой (`SQLGenPostProcessor`).
- `SQLCorrection`, `SQLDiagnosis`, `SQLRegeneration`, `SQLTablesExtraction` — диагностика ошибок, исправление и извлечение таблиц из SQL.
- `SQLAnswer` — потоковая генерация текстового ответа по данным.
- `SQLQuestion` — генерация текстового вопроса по SQL.
- `ChartGeneration`, `ChartAdjustment` — генерация и корректировка Vega-Lite схем (`ChartDataPreprocessor`, `ChartGenerationPostProcessor`).
- `DataAssistance`, `MisleadingAssistance`, `UserGuideAssistance` — диалоговые ассистенты (со стримингом).
- `QuestionRecommendation`, `RelationshipRecommendation`, `SemanticsDescription` — генерация рекомендаций и описаний моделей.

---

### 3.4. Providers & Engines Layer (`wren-ai-service/src/providers/`)

Конкретные реализации абстракций из `core/`:

- **LLM (`providers/llm/`)**:
  - `LitellmLLMProvider` — интеграция с различными LLM-провайдерами (OpenAI, Anthropic, Gemini, Azure, Ollama и др.) через LiteLLM, поддержка роутинга и fallback-моделей.
  - `ChatMessage`, `ChatRole`, `StreamingChunk` — унифицированные модели сообщений и потоковых чанков.
- **Embedders (`providers/embedder/`)**:
  - `FastEmbedProvider` (`FastEmbedTextEmbedder`, `FastEmbedDocumentEmbedder`) — локальные эмбеддинги.
  - `LitellmEmbedderProvider` (`AsyncTextEmbedder`, `AsyncDocumentEmbedder`) — облачные/API эмбеддинги через LiteLLM.
- **Document Store (`providers/document_store/qdrant.py`)**:
  - `QdrantProvider` — управление коллекциями Qdrant.
  - `AsyncQdrantDocumentStore` и `AsyncQdrantEmbeddingRetriever` — асинхронная запись, удаление и векторный поиск документов.
- **SQL Engines (`providers/engine/wren.py`)**:
  - `WrenUI` — выполнение SQL через API `wren-ui`.
  - `WrenIbis` — взаимодействие с Ibis-сервером (`execute_sql`, `dry_plan`, `get_func_list`, `get_sql_knowledge`).
  - `WrenEngine` — прямое выполнение SQL через `wren-engine`.

---

## 4. Пример сквозного потока (на базе `AskService`)

1. Клиент отправляет вопрос в `POST /v1/asks` → создаётся задача в `AskService.ask()`.
2. `AskService` подбирает подходящие навыки через `SkillsService.match_skills()`.
3. `IntentClassification` определяет, требует ли вопрос генерации SQL (`TEXT_TO_SQL`) или обычного ответа (`GENERAL` / `USER_GUIDE`).
4. Параллельно выполняются Retrieval-пайплайны: `DbSchemaRetrieval`, `SqlPairsRetrieval`, `Instructions`, `SqlFunctions`, `SqlKnowledges`.
5. `SQLGenerationReasoning` (стриминг) формирует план запроса, затем `SQLGeneration` генерирует SQL и валидирует его через `SQLGenPostProcessor` → `Engine.execute_sql(..., dry_run=True)`.
6. При ошибке валидации запускается `SQLCorrection` (до `max_sql_correction_retries` попыток).
7. Результат сохраняется в кэше `AskService` и отдаётся клиенту через polling (`get_ask_result`) или SSE-стрим (`get_ask_streaming_result`).
